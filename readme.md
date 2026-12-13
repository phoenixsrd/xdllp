# xdllp

Bot do Telegram que recebe links de posts do X (Twitter) e devolve os vídeos direto no chat. Usa a API do Telegram via MTProto (Telethon), então envia arquivos de até 2 GB, em vez do limite de 50 MB da Bot API comum.

## Como funciona

1. Você envia um ou mais links de posts do X com vídeo (até 5 por mensagem).
2. O bot busca o vídeo em várias fontes, nesta ordem: fxtwitter, vxtwitter, syndication do X e yt-dlp. Com cookies configurados, o yt-dlp passa a ser a primeira fonte.
3. Baixa o arquivo para uma pasta temporária, aceitando apenas URLs do domínio `twimg.com` (inclusive depois de redirecionamentos).
4. Envia para o chat com legenda (autor, link e texto do post), mostrando o progresso do upload, e apaga o arquivo depois.
5. Links já enviados recentemente são reenviados na hora, sem baixar de novo (cache em memória de até 200 vídeos, zerado ao reiniciar).

Vários links são processados em paralelo, até o limite definido em `MAX_PARALLEL`. O que passar do limite fica como "Na fila..." até abrir vaga.

## Requisitos

- Python 3.10 ou superior
- Um bot criado no @BotFather
- `API_ID` e `API_HASH` de https://my.telegram.org (em **API development tools**)
- Seu ID numérico do Telegram, no @userinfobot (recomendado, para restringir o uso)

## Estrutura

```
bot.py
requirements.txt
.env.example
.gitignore
```

Arquivos gerados ou criados por você, que nunca devem ir para o GitHub: `.env`, `cookies.txt` e `bot_session.session`.

## Configuração

Copie `.env.example` para `.env` na mesma pasta do `bot.py` e preencha:

| Variável | Descrição |
|---|---|
| `API_ID` | ID do app em my.telegram.org |
| `API_HASH` | Hash do app em my.telegram.org |
| `BOT_TOKEN` | Token do @BotFather |
| `ALLOWED_IDS` | Recomendado. IDs numéricos autorizados, separados por vírgula. Vazio libera para todos |
| `MAX_PARALLEL` | Opcional. Quantos downloads rodam ao mesmo tempo. Padrão 3 (no celular, use 2 ou 3) |
| `COOKIES_FILE` | Opcional. Caminho absoluto de um `cookies.txt` do X, para posts com conteúdo sensível. Vazio desativa |

Exemplo de `.env`:

```env
API_ID=12345678
API_HASH=abcdef1234567890abcdef1234567890
BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrSTUvwxYZ
ALLOWED_IDS=987654321
MAX_PARALLEL=2
COOKIES_FILE=
```

> Nunca suba o `.env`, o `cookies.txt` nem o arquivo `.session` para o GitHub. Eles guardam suas credenciais, o login do bot e a sessão da sua conta do X. Se algo vazar, revogue o token no @BotFather com `/revoke` e gere os cookies de novo.

### Cookies (opcional)

Só são necessários para posts de conteúdo sensível ou que exigem login.

1. Entre no X em um navegador. Prefira uma conta secundária, porque o uso de cookies pode levar a restrições na conta.
2. Exporte os cookies de `x.com` no formato Netscape com uma extensão como "Get cookies.txt LOCALLY".
3. Salve como `cookies.txt` ao lado do `bot.py` e coloque o caminho absoluto em `COOKIES_FILE`. O caminho não aceita `~`.

## Termux (Android)

1. Instale o Termux pelo **F-Droid** ou GitHub, não pela Play Store.
2. Instale os pacotes:

```
pkg update && pkg upgrade -y
pkg install python git tmux -y
pip install telethon requests yt-dlp hachoir python-dotenv
```

3. Opcional, para acelerar muito o upload (leva de 5 a 10 minutos para compilar, mantenha a tela ligada; se falhar, ignore):

```
pkg install rust binutils clang make openssl libffi -y
export CARGO_BUILD_TARGET="$(rustc -vV | sed -n 's|host: ||p')"
pip install --upgrade pip wheel setuptools
pip install cryptg
```

4. Coloque os arquivos em uma pasta (por exemplo `~/xbot`) e crie o `.env` com `nano .env` (salvar: `Ctrl+O`, `Enter`, sair: `Ctrl+X`).
5. Rode:

```
cd ~/xbot
termux-wake-lock
tmux new -s bot
python bot.py
```

6. Controles do tmux:

| Ação | Comando |
|---|---|
| Sair sem parar o bot | `Ctrl+B` e depois `D` |
| Voltar ao console | `tmux attach -t bot` |
| Parar o bot | `Ctrl+C` dentro do tmux |

7. Nas configurações do Android, em Apps > Termux > Bateria, escolha **Sem restrições**. Sem isso o sistema pode matar o bot em segundo plano.

### Iniciar sozinho ao ligar o celular

1. Instale o app **Termux:Boot** (F-Droid) e abra-o uma vez para registrar as permissões.
2. Crie o arquivo `~/.termux/boot/bot.sh`:

```
mkdir -p ~/.termux/boot
nano ~/.termux/boot/bot.sh
```

3. Cole o conteúdo:

```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
tmux new -d -s bot 'cd ~/xbot && python bot.py'
```

4. Dê permissão de execução:

```
chmod +x ~/.termux/boot/bot.sh
```

## VS Code / Linux / Windows

1. Abra a pasta no VS Code e, no terminal, crie o ambiente virtual:

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

No Windows, a ativação é `venv\Scripts\activate`. Se o `cryptg` falhar, remova-o do `requirements.txt` e instale o resto.

2. Crie o `.env` a partir do `.env.example`.
3. Rode:

```
python bot.py
```

4. Para deixar em segundo plano no Linux, use `tmux new -s bot` e rode o bot dentro dele. Em servidores, um serviço `systemd` também funciona.

## Uso

Envie `/start` ou `/help` para ver a mensagem inicial e depois mande de 1 a 5 links na mesma mensagem, por exemplo:

```
https://x.com/usuario/status/1234567890
```

Também funcionam links de `twitter.com`, `fxtwitter.com`, `fixupx.com` e `vxtwitter.com`. Em grupos, o bot só responde quando a mensagem tem um link válido.

## Manutenção

| Situação | O que fazer |
|---|---|
| Atualizar o código | `git pull` e reiniciar o bot |
| Parou de baixar vídeos | `pip install -U yt-dlp` e reinicie o bot |
| Bibliotecas sumiram após atualizar o Python | `pip install -r requirements.txt` (no Termux, sem o `cryptg` se ele não compilar) |
| Erro de variável ausente | Confira se o `.env` está na mesma pasta do `bot.py` e com o nome certo |
| Erro 409 ou bot duplicado | Rode `pkill -f bot.py` para fechar instâncias antigas e inicie apenas uma |
| Precisa refazer o login do bot | Apague o arquivo `bot_session.session` e inicie o `python bot.py` de novo |

## Problemas comuns

- **Fica em "Enviando..." sem avançar:** o upload é lento sem o `cryptg`, principalmente no celular. A porcentagem atualiza a cada poucos segundos. Se ela sobe, é só esperar. Confirme o `cryptg` com `pip show cryptg`.
- **Erro 409 ou o bot não responde:** o mesmo `BOT_TOKEN` está ativo em outro lugar. Rode o bot em um único dispositivo por vez.
- **"Não achei vídeo nesse post":** o post pode não ter vídeo, ou exigir login (conteúdo sensível). Configure o `COOKIES_FILE`.
- **O bot não responde em grupos:** no @BotFather, use `/setprivacy` e escolha **Disable**, ou torne o bot administrador do grupo. Depois remova e adicione o bot de novo no grupo.
- **O bot morre sozinho no Android:** desative a otimização de bateria do Termux e use o `termux-wake-lock`.

## Limites

- Tamanho máximo de 2 GB por vídeo e tempo máximo de download de 10 minutos.
- Até 5 links por mensagem.
- O arquivo `bot_session.session` guarda o login do bot. Se apagar, o bot só faz login de novo.