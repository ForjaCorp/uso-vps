# uso-vps

Painel privado do consumo da VPS da Forja: por projeto e por dono, picos, o que está parado e o que sobra no disco.

O dono vem do nome do projeto na Coolify, no formato `Dono - Projeto`.

| Arquivo | Onde roda | O que faz |
|---|---|---|
| `coletar.py` | servidor, como root | lê o Sentinel (7 dias), nomes e estados no banco da Coolify e o Docker; grava `www/data/` |
| `app/server.py` | container | página com login (sessão de 30 dias) |

A coleta só lê. Os dias resumidos ficam em `www/data/historico.json`, por até 400 dias.

## Instalação

1. Crie `/opt/uso-vps/www/data` e `/opt/uso-vps/auth` e copie `coletar.py` e `senha.sh` para `/opt/uso-vps` (o repositório é privado, então não há clone no servidor).
2. Agende em `/etc/cron.d/uso-vps`:
   ```
   */10 * * * * root /usr/bin/python3 -I /opt/uso-vps/coletar.py >>/var/log/uso-vps.log 2>&1
   ```
3. Na Coolify, crie uma Application do repositório, build pack Docker Compose, e aponte o domínio com HTTPS para a porta 80.
4. Defina a senha: `ssh -t root@SERVIDOR /opt/uso-vps/senha.sh`

Quando `coletar.py` mudar: `scp coletar.py root@SERVIDOR:/opt/uso-vps/`.

## Limites

- CPU por container é em núcleos; a do servidor é em % do total.
- Containers com o mesmo serviço em deploys diferentes contam como um só.
- Volume usado por dois containers é contado nos dois.
- "Sem uso" no disco é o cálculo do Docker; volume sem uso pode ter dados.
