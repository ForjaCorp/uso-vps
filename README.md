# uso-vps

Painel do consumo de um servidor com [Coolify](https://coolify.io): quanto cada projeto e cada dono gasta de CPU e memória, os picos e quem os puxou, o que está parado e o que sobra no disco.

Sem banco próprio e sem dependências no servidor além do Docker e do Python 3. Feito para uma instalação com a Coolify e o Sentinel no mesmo servidor (localhost), testado na Coolify 4.7.13.

## Antes de instalar

- Ligue o **Sentinel** com métricas no servidor (Servers > Sentinel).
- Para agrupar por dono, nomeie os projetos como `Dono - Projeto`. Sem isso, aparecem como "Sem dono".

## Como funciona

| Arquivo | Onde roda | O que faz |
|---|---|---|
| `coletar.py` | servidor, como root | lê o Sentinel (7 dias), nomes e estados no banco da Coolify e o Docker; grava `www/data/` |
| `coletar.py amostra` | servidor, a cada minuto | guarda o que roda fora de container: o runner do agentes.chat (se houver) e o Docker |
| `app/server.py` | container | página com login (sessão de 30 dias) |

A coleta só lê. Os dias resumidos ficam em `www/data/historico.json`, por até 400 dias.

## Instalação

No servidor, como root:

1. `git clone https://github.com/ForjaCorp/uso-vps /opt/uso-vps && mkdir -p /opt/uso-vps/www/data /opt/uso-vps/auth`
2. Agende em `/etc/cron.d/uso-vps`:
   ```
   */10 * * * * root /usr/bin/python3 -I /opt/uso-vps/coletar.py >>/var/log/uso-vps.log 2>&1
   * * * * * root /usr/bin/python3 -I /opt/uso-vps/coletar.py amostra >>/var/log/uso-vps.log 2>&1
   ```
3. Na Coolify, crie uma Application do repositório, build pack Docker Compose, e aponte um domínio com HTTPS para a porta 80 (o cookie de sessão exige HTTPS).
4. Defina usuário e senha, num terminal: `ssh -t root@SERVIDOR /opt/uso-vps/senha.sh`

O fuso dos dias do histórico é `America/Fortaleza`; para outro, defina `FUSO` na linha do cron (ex.: `FUSO=Europe/Lisbon`).

A coleta não vai na imagem: quando `coletar.py` mudar, rode `git -C /opt/uso-vps pull` no servidor.

## Limites

- O uso de swap e o *steal* vêm do `sysstat`; sem ele, ficam zerados.
- Fora de container, só o que está na lista `NO_SERVIDOR` de `coletar.py` aparece com nome, e a partir da instalação.
- O que dura menos de um minuto pode escapar da amostra.
- CPU por container é em núcleos; a do servidor é em % do total.
- Containers do mesmo serviço em deploys diferentes contam como um só.
- Volume usado por dois containers é contado nos dois.
- "Sem uso" no disco é o cálculo do Docker; volume sem uso pode ter dados.
- A leitura do banco depende das tabelas internas da Coolify e pode quebrar numa atualização.
- Quem tem a senha vê os nomes de todos os projetos e containers.

## Licença

[GPL-3.0](LICENSE).
