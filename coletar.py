#!/usr/bin/env python3
"""Roda no servidor, como root. Só lê o sistema (Sentinel, banco da Coolify, Docker, sysstat).

Sem argumento, grava o painel em www/data/. Com "amostra", guarda o que roda fora de container."""
import glob, json, os, re, sqlite3, subprocess, sys, time
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
DADOS = os.environ.get("DADOS", os.path.join(AQUI, "www", "data"))
SENTINEL = os.environ.get("SENTINEL", "/data/coolify/sentinel/metrics.sqlite")
FUSO = ZoneInfo(os.environ.get("FUSO", "America/Fortaleza"))
BALDE, HORA = 300, 3600
AMOSTRAS = os.environ.get("AMOSTRAS", os.path.join(AQUI, "amostras.sqlite"))
# O que roda direto no servidor, fora de container, e o Sentinel não vê.
RUNNER = "host:agentes-runner"
NO_SERVIDOR = {
    RUNNER: ("agentes.chat: runner (Claude Code e Codex)", ["user.slice/user-*.slice/user@*.service/app.slice/agentes-runner.service"]),
    "host:docker": ("Docker (o próprio motor)", ["system.slice/docker.service", "system.slice/containerd.service"]),
}
TROCA_ALTA = 100  # páginas de swap lidas ou gravadas por segundo: daí para cima, pesa
BANCOS = ["postgresqls", "mysqls", "mariadbs", "mongodbs", "redis", "keydbs", "dragonflies", "clickhouses"]

def roda(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=300).stdout

def linhas(sql):
    saida = roda("docker", "exec", "coolify-db", "psql", "-U", "coolify", "-d", "coolify", "-Atc",
                 f"select coalesce(json_agg(t), '[]') from ({sql}) t")
    return json.loads(saida)

def coolify():
    """Recursos (aplicações, serviços e bancos) com o projeto de cada um. Só nomes e estados."""
    projetos = {p["id"]: p for p in linhas("select id, uuid, name from projects")}
    ambientes = {a["id"]: a["project_id"] for a in linhas("select id, project_id from environments")}
    recursos = {}
    def junta(tabela, tipo, estado="status"):
        for r in linhas(f"select id, uuid, name, environment_id, {estado} as status from {tabela} where deleted_at is null"):
            p = projetos.get(ambientes.get(r["environment_id"]))
            if p:
                recursos[r["uuid"]] = {"nome": r["name"], "tipo": tipo, "status": r["status"], "projeto": p["uuid"], "id": r["id"]}
    junta("applications", "aplicação")
    junta("services", "serviço", "null")
    for b in BANCOS:
        junta("standalone_" + b, "banco")
    partes = defaultdict(list)
    for t in ("service_applications", "service_databases"):
        for r in linhas(f"select service_id, status from {t} where deleted_at is null"):
            partes[r["service_id"]].append(r["status"] or "")
    for r in recursos.values():
        if r["tipo"] == "serviço":
            st = partes.get(r["id"], [])
            vivos = [s for s in st if s.startswith(("running", "starting", "restarting"))]
            ruins = [s for s in vivos if "unhealthy" in s or s.startswith("restarting")]
            r["status"] = "exited" if not vivos else "running:unhealthy" if ruins else "running"
    return {p["uuid"]: p["name"] for p in projetos.values()}, recursos

def dono_de(nome):
    return nome.split(" - ", 1)[0] if " - " in nome else "Sem dono"

def chave_container(cid):
    """Tira o carimbo do deploy, para o mesmo serviço não virar um container novo a cada publicação."""
    return re.sub(r"-(\d{8}t\d{6}|\d{12})$", "", cid, flags=re.I)

def classifica(chave, recursos, nomes):
    """(id do grupo, nome, dono, recurso, nome curto do container)."""
    for uuid in re.findall(r"[a-z0-9]{24}", chave):
        r = recursos.get(uuid)
        if r:
            curto = chave.replace(uuid, "").strip("-") or r["nome"]
            nome = nomes[r["projeto"]]
            return r["projeto"], nome, dono_de(nome), r["nome"], curto
    if chave.startswith("coolify"):
        return "coolify", "Coolify (plataforma)", "Plataforma", "coolify", chave
    return "fora", "Fora da Coolify", "Fora da Coolify", chave, chave

def programa(pid):
    """Nome do programa: para node, bun, python e shell, o nome do script que rodam."""
    with open(f"/proc/{pid}/cmdline", "rb") as f:
        args = [a for a in f.read().decode("utf-8", "replace").split("\0") if a]
    if not args:
        return ""
    nome = os.path.basename(args[0].split(" ")[0])
    if nome in ("node", "bun", "python", "python3", "sh", "bash"):
        script = next((a for a in args[1:] if not a.startswith("-")), "")
        if script and " " not in script:
            nome = os.path.splitext(os.path.basename(script))[0]
    return nome[:40]

def amostra(agora=None):
    """Roda a cada minuto: memória e CPU, por programa, do que está fora de container."""
    agora = agora or time.time()
    db = sqlite3.connect(AMOSTRAS, timeout=30)
    db.executescript("""create table if not exists amostras(t int, grupo text, prog text, cpu real, mem int);
        create index if not exists amostras_t on amostras(t);
        create table if not exists antes(chave text primary key, valor real, t real);""")
    antes = {k: (v, t) for k, v, t in db.execute("select * from antes")}
    novos, tique = [], os.sysconf("SC_CLK_TCK")
    for grupo, (_, caminhos) in NO_SERVIDOR.items():
        progs, total, t_total = defaultdict(lambda: [0.0, 0]), 0.0, None
        for pasta in [p for c in caminhos for p in glob.glob("/sys/fs/cgroup/" + c)]:
            try:
                with open(pasta + "/cpu.stat") as f:
                    uso = int(f.readline().split()[1]) / 1e6
                with open(pasta + "/cgroup.procs") as f:
                    pids = f.read().split()
            except OSError:
                continue
            if pasta in antes and uso >= antes[pasta][0]:
                total += (uso - antes[pasta][0]) / (agora - antes[pasta][1]) * 100
                t_total = antes[pasta][1]
            novos.append((pasta, uso, agora))
            for pid in pids:
                try:
                    nome = programa(pid)
                    with open(f"/proc/{pid}/stat") as f:
                        campos = f.read().rsplit(")", 1)[1].split()
                    with open(f"/proc/{pid}/status") as f:
                        mem = sum(int(l.split()[1]) * 1024 for l in f if l.startswith(("RssAnon", "RssShmem")))
                except (OSError, IndexError):
                    continue
                if not nome:
                    continue
                cpu, chave = (int(campos[11]) + int(campos[12])) / tique, f"{pid}:{campos[19]}"
                if chave in antes:
                    progs[nome][0] += max(0, cpu - antes[chave][0]) / (agora - antes[chave][1]) * 100
                novos.append((chave, cpu, agora))
                progs[nome][1] += mem
        if t_total:
            # o que nasceu e morreu entre duas amostras só aparece no total do grupo
            resto = total - sum(v[0] for v in progs.values())
            if resto >= 1:
                progs["processos curtos"][0] += resto
        db.executemany("insert into amostras values(?,?,?,?,?)", [(int(agora), grupo, n, round(c, 2), m) for n, (c, m) in progs.items()])
    db.execute("delete from antes")
    db.executemany("insert or replace into antes values(?,?,?)", novos)
    db.execute("delete from amostras where t < ?", (agora - 8 * 86400,))
    db.commit()

def do_servidor():
    """{(grupo, programa): {balde: [cpu, mem]}} a partir das amostras."""
    if not os.path.exists(AMOSTRAS):
        return {}
    db = sqlite3.connect(f"file:{AMOSTRAS}?mode=ro", uri=True, timeout=30)
    vezes = dict(db.execute(f"select t/{BALDE}, count(distinct t) from amostras group by 1"))
    series = defaultdict(dict)
    for grupo, prog, b, cpu, mem in db.execute(f"select grupo, prog, t/{BALDE}, sum(cpu), sum(mem) from amostras group by 1, 2, 3"):
        # divide pelo total de amostras do balde: quem só apareceu numa delas pesa uma fração
        series[grupo, prog][b * BALDE] = [cpu / vezes[b], mem / vezes[b]]
    return series

def do_sar():
    """[(instante, steal em %, páginas de swap por segundo)] do sysstat, se houver."""
    pontos = []
    for arquivo in glob.glob("/var/log/sysstat/sa??"):
        try:
            j = json.loads(roda("sadf", "-j", arquivo, "--", "-u", "-W"))
            for e in j["sysstat"]["hosts"][0]["statistics"]:
                if "cpu-load" not in e:
                    continue
                c = e["timestamp"]
                t = datetime.strptime(c["date"] + " " + c["time"], "%Y-%m-%d %H:%M:%S")
                t = t.replace(tzinfo=timezone.utc).timestamp() if c.get("utc") else t.timestamp()
                s = e.get("swap-pages", {})
                pontos.append((int(t), e["cpu-load"][0]["steal"], s.get("pswpin", 0) + s.get("pswpout", 0)))
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            continue
    return sorted(pontos)

def media(v):
    return sum(v) / len(v) if v else 0

def coleta(agora=None):
    agora = agora or time.time()
    db = sqlite3.connect(f"file:{SENTINEL}?mode=ro", uri=True, timeout=30)
    q = lambda sql: db.execute(sql).fetchall()
    nomes, recursos = coolify()
    docker = {}
    for l in roda("docker", "ps", "-a", "--format", "{{.Names}}\t{{.State}}\t{{.Status}}").splitlines():
        nome, estado, texto = l.split("\t")
        docker[chave_container(nome).lower()] = (estado, texto)

    # baldes de 5 minutos: amostras antigas e novas têm intervalos diferentes e assim pesam igual
    cont = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))  # chave -> balde -> [cpu, mem]
    vistos = defaultdict(int)
    for tabela, col, i in (("container_cpu_usage", "percent", 0), ("container_memory_usage", "used", 1)):
        for cid, b, v in q(f"select container_id, time/{BALDE*1000}, avg({col}) from {tabela} group by 1, 2"):
            k = chave_container(cid)
            # na troca de um deploy o velho e o novo convivem: fica o maior, sem somar
            cont[k][b * BALDE][i] = max(cont[k][b * BALDE][i], v)
            vistos[k] = max(vistos[k], b * BALDE)
    host = {}
    for i, sql in enumerate((f"select time/{BALDE*1000}, avg(percent) from cpu_usage group by 1",
                             f"select time/{BALDE*1000}, avg(used) from memory_usage group by 1")):
        for b, v in q(sql):
            host.setdefault(b * BALDE, [0.0, 0.0])[i] = v
    baldes = sorted(host)
    horas = sorted({b - b % HORA for b in baldes})

    fora_de_container = do_servidor()
    for (grupo, prog), serie in fora_de_container.items():
        k = f"{grupo}/{prog}"
        cont[k].update(serie)
        vistos[k] = max(serie)

    cpus = os.cpu_count()
    estados = {chave_container(r[0]).lower(): r[1:] for r in q("select container_id, state, health_status, restart_count, time from container_status order by time")}
    disco = {}
    for cid, w, v in q("select container_id, writable_layer, volumes_total from container_disk_usage order by time"):
        disco[chave_container(cid)] = w + v

    grupos = {}
    info = {}
    for k, serie in cont.items():
        gid, gnome, dono, recurso, curto = classifica(k, recursos, nomes)
        ativo = docker.get(k.lower(), ("", ""))[0] == "running"
        no_servidor = k.startswith("host:")
        if no_servidor:
            gid, curto = k.split("/", 1)
            gnome, recurso = NO_SERVIDOR[gid][0], curto
            ativo = vistos[k] > agora - 900
            # o runner é do mesmo dono do projeto onde está o agentes.chat
            dono = "Plataforma" if gid != RUNNER else next((dono_de(nomes[r["projeto"]]) for r in recursos.values() if r["nome"] == "agentes-chat"), "Sem dono")
        # containers de build e de deploy duram minutos e não são de projeto nenhum
        if gid == "fora" and not ativo and len(serie) < 12:
            gid, gnome, dono, recurso, curto = "temp", "Builds e temporários", "Plataforma", "temporários", "temporários"
        info[k] = (gid, curto)
        g = grupos.setdefault(gid, {"id": gid, "nome": gnome, "dono": dono, "serie": defaultdict(lambda: [0.0, 0.0]), "containers": []})
        for b, (c, m) in serie.items():
            g["serie"][b][0] += c
            g["serie"][b][1] += m
        if ativo or (gid not in ("temp",) and not no_servidor and k.lower() in docker):
            e = estados.get(k.lower())
            g["containers"].append({"nome": curto, "recurso": recurso, "estado": "running" if no_servidor else docker.get(k.lower(), ("sumiu", ""))[0],
                "texto": docker.get(k.lower(), ("", ""))[1], "saude": e[1] if e else "", "reinicios": e[2] if e else 0,
                "disco": disco.get(k, 0), **resumo(serie, agora, vistos[k])})
    projetos = []
    for g in grupos.values():
        s = g.pop("serie")
        g.update(resumo(s, agora, max(s)))
        g["disco"] = sum(c["disco"] for c in g["containers"])
        g["serie_cpu"] = [round(media([s[b][0] for b in range(h, h + HORA, BALDE) if b in s]), 2) for h in horas]
        g["serie_mem"] = [round(media([s[b][1] for b in range(h, h + HORA, BALDE) if b in s])) for h in horas]
        g["containers"].sort(key=lambda c: -c["agora"]["mem"])
        projetos.append(g)

    def picos(i):
        achados = []
        for b in sorted(baldes, key=lambda b: -host[b][i]):
            if all(abs(b - p["t"]) >= 2 * HORA for p in achados):
                quem = sorted(((s[b][i], k) for k, s in cont.items() if b in s), reverse=True)[:3]
                # memória que nenhum container nem programa acompanhado explica
                resto = host[b][i] - sum(s[b][i] for s in cont.values() if b in s) if i == 1 else 0
                achados.append({"t": b, "valor": round(host[b][i], 2), "resto": round(resto) if resto > 2 * 1024**3 else 0, "quem": [
                    {"projeto": grupos[info[k][0]]["nome"], "container": info[k][1], "valor": round(v, 2)} for v, k in quem]})
            if len(achados) == 6:
                break
        return achados

    mem = q("select total, used from memory_usage order by time desc limit 1")[0]
    hs = q("select uptime_seconds, swap_total, swap_used from host_status")[0]
    carga = q("select load1 from load_average order by time desc limit 1")[0][0]
    st = os.statvfs("/")
    disco_total = st.f_blocks * st.f_frsize
    recentes = [b for b in baldes if b > agora - 900] or baldes[-1:]
    com_recurso = {r["projeto"] for r in recursos.values()}
    sar = [p for p in do_sar() if p[0] > agora - 7 * 86400]
    troca = [p[2] for p in sar if p[0] > agora - 1800]
    dados = {
        "gerado": int(agora), "inicio": baldes[0], "fim": baldes[-1],
        "servidor": {"cpus": cpus, "cpu": round(media([host[b][0] for b in recentes]), 1), "mem_total": mem[0], "mem_usada": mem[1],
                     "swap_total": hs[1], "swap_usada": hs[2], "disco_total": disco_total,
                     "disco_usado": disco_total - st.f_bfree * st.f_frsize, "carga": carga, "ligado_s": hs[0],
                     "troca": round(max(troca, default=0), 1), "troca_alta": max(troca, default=0) > TROCA_ALTA,
                     "steal": round(media([p[1] for p in sar if p[0] > agora - 3600]), 1)},
        "horas": horas,
        "host": {nome: [round(f([host[b][i] for b in range(h, h + HORA, BALDE) if b in host] or [0]), 1) for h in horas]
                 for nome, i, f in (("cpu_med", 0, media), ("cpu_max", 0, max), ("mem_med", 1, media), ("mem_max", 1, max))},
        "steal": {nome: [round(f([p[1] for p in sar if h <= p[0] < h + HORA] or [0]), 1) for h in horas]
                  for nome, f in (("med", media), ("max", max))},
        "projetos": sorted(projetos, key=lambda g: -g["d7"]["mem"]),
        "picos": {"cpu": picos(0), "mem": picos(1)},
        "recursos": [{"projeto": nomes[r["projeto"]], "dono": dono_de(nomes[r["projeto"]]), "nome": r["nome"], "tipo": r["tipo"], "status": r["status"] or ""} for r in recursos.values()],
        "vazios": sorted(n for u, n in nomes.items() if u not in com_recurso),
        "docker": [json.loads(l) for l in roda("docker", "system", "df", "--format", "{{json .}}").splitlines()],
    }
    return dados, host, {g["id"]: g for g in projetos}, cont, info

def resumo(serie, agora, ultimo):
    """Médias e máximos de 24 h e 7 dias. Balde sem amostra conta como não existir, não como zero."""
    r = {}
    for nome, janela in (("h24", 86400), ("d7", 7 * 86400)):
        v = [x for b, x in serie.items() if b > agora - janela]
        r[nome] = {"cpu": round(media([x[0] for x in v]), 2), "cpu_max": round(max([x[0] for x in v], default=0), 2),
                   "mem": round(media([x[1] for x in v])), "mem_max": round(max([x[1] for x in v], default=0)),
                   "horas": round(len(v) * BALDE / HORA, 1)}
    vivo = ultimo > agora - 900
    r["agora"] = {"cpu": round(serie[ultimo][0], 2) if vivo else 0, "mem": round(serie[ultimo][1]) if vivo else 0}
    return r

def historico(antigo, dados, host, cont, info, nomes_grupos):
    """Um resumo por dia, para o histórico passar dos 7 dias que o Sentinel guarda."""
    dia = lambda b: datetime.fromtimestamp(b, FUSO).strftime("%Y-%m-%d")
    por_dia = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0.0, 0.0])))
    for k, serie in cont.items():
        for b, (c, m) in serie.items():
            x = por_dia[dia(b)][info[k][0]][b]
            x[0] += c
            x[1] += m
    hdia = defaultdict(list)
    for b, v in host.items():
        hdia[dia(b)].append(v)
    dias = antigo.get("dias", {})
    for d, v in hdia.items():
        velho = dias.get(d, {})
        # o dia mais antigo vai sumindo do Sentinel: não troca um resumo completo por um pedaço
        if velho.get("amostras", 0) > len(v):
            continue
        hoje = d == dia(dados["gerado"])
        dias[d] = {"amostras": len(v), "cpu": round(media([x[0] for x in v]), 1), "cpu_max": round(max(x[0] for x in v), 1),
                   "mem": round(media([x[1] for x in v])), "mem_max": round(max(x[1] for x in v)),
                   "swap_max": max(velho.get("swap_max", 0), dados["servidor"]["swap_usada"] if hoje else 0),
                   "projetos": {g: {"cpu": round(media([x[0] for x in s.values()]), 2), "mem": round(media([x[1] for x in s.values()])),
                                    "mem_max": round(max(x[1] for x in s.values()))} for g, s in por_dia[d].items()}}
    nomes = {**antigo.get("nomes", {}), **{g: {"nome": p["nome"], "dono": p["dono"]} for g, p in nomes_grupos.items()}}
    return {"dias": dict(sorted(dias.items())[-400:]), "nomes": nomes}

def grava(nome, valor):
    destino = os.path.join(DADOS, nome)
    with open(destino + ".tmp", "w") as f:
        json.dump(valor, f, ensure_ascii=False, separators=(",", ":"))
    os.chmod(destino + ".tmp", 0o644)
    os.replace(destino + ".tmp", destino)

def main():
    if sys.argv[1:] == ["amostra"]:
        return amostra()
    os.makedirs(DADOS, exist_ok=True)
    dados, host, grupos, cont, info = coleta()
    try:
        with open(os.path.join(DADOS, "historico.json")) as f:
            antigo = json.load(f)
    except FileNotFoundError:
        antigo = {}
    grava("historico.json", historico(antigo, dados, host, cont, info, grupos))
    grava("vps.json", dados)

if __name__ == "__main__":
    main()
