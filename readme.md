# ShortsAI / HORCVS — Backend

API em FastAPI para analisar vídeos do YouTube ou enviados pelo usuário, gerar cortes curtos com transcrição e exportar vídeos com legendas. Este repositório contém o **backend**; não há frontend incluído nesta estrutura.

## Aviso sobre desempenho

O tempo de processamento varia conforme o poder computacional disponível em cada máquina. A geração dos vídeos usa **FFmpeg** para decodificar, cortar, redimensionar e codificar os arquivos; a transcrição usa **faster-whisper**, que carrega o modelo `base` em **CPU**, com `int8`. Vídeos longos, alta resolução, vários cortes e pouca CPU ou memória podem aumentar consideravelmente o tempo de espera.

O processamento não tem duração garantida. A configuração define `MAX_CONCURRENT_PROCS=3`, mas a aceleração por GPU não é habilitada automaticamente. Portanto, a velocidade depende do hardware, da carga do sistema e do tamanho dos vídeos.

## O que o backend oferece

- Análise de metadados e download de vídeos do YouTube com `yt-dlp`.
- Upload de vídeo para contas com plano pago.
- Transcrição local do áudio com faster-whisper.
- Pontuação de trechos por confiança da transcrição, densidade textual, termos de destaque, posição e duração.
- Seleção de até cinco trechos sem sobreposição e geração de previews.
- Saída nos formatos `9:16`, `1:1` e `16:9`; o recorte inteligente usa detecção de rosto quando disponível.
- Exportação MP4 com legendas ASS configuráveis (fonte, tamanho, cores, contorno, posição e estilo).
- Contas, verificação de e-mail, autenticação JWT, preferências, créditos, planos e fontes personalizadas.

## Tecnologias e pré-requisitos

- Python 3.11 recomendado.
- FFmpeg **e FFprobe** instalados no sistema e acessíveis no `PATH`.
- Dependências Python de [`requirements.txt`](./requirements.txt).
- Dependências importadas pelo código que ainda não estão listadas nesse arquivo: `bcrypt`, `PyJWT`, `python-dotenv`, `psutil`, `email-validator`, `opencv-python`, `mediapipe` e `numpy`.

No Ubuntu/Debian:

```bash
sudo apt update
sudo apt install -y ffmpeg python3.11 python3.11-venv
```

## Instalação e execução local

Execute os comandos na raiz do projeto:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install bcrypt PyJWT python-dotenv psutil email-validator opencv-python mediapipe numpy
uvicorn main:app --host 0.0.0.0 --port 8000
```

O servidor fica em `http://localhost:8000`. A documentação interativa da API fica em [`/docs`](http://localhost:8000/docs) e a alternativa OpenAPI em [`/redoc`](http://localhost:8000/redoc).

Na inicialização, o backend cria ou atualiza o banco SQLite `shortsai.db` e os diretórios necessários (`outputs/`, `downloads/`, `uploads/`, `fonts/` e `logs/`). O FFmpeg é procurado na inicialização; sem ele, o backend não inicia.

## Configuração

O arquivo `.env` é carregado da raiz do projeto. Configure pelo menos uma chave estável para sessões JWT:

```dotenv
SECRET_KEY=gere-uma-chave-aleatoria-longa
JWT_SECRET=gere-outra-chave-aleatoria-longa
```

Por exemplo, gere valores localmente com `openssl rand -hex 32`. Sem essas variáveis, o código usa uma chave aleatória ao iniciar, o que invalida tokens depois de reiniciar o processo. Nunca publique chaves ou credenciais.

Para verificação de e-mail e redefinição de senha, configure também o SMTP:

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=seu-email
SMTP_PASS=sua-senha-de-aplicativo
SMTP_FROM=seu-email
```

O download do YouTube pode exigir autenticação dependendo do vídeo e das restrições do YouTube. Se necessário, coloque um `cookies.txt` válido na raiz do projeto; mantenha-o privado e não o versione.

## Fluxo de processamento

1. O backend obtém os metadados do vídeo e valida sua duração.
2. O vídeo é baixado do YouTube ou lido do upload autorizado.
3. O faster-whisper transcreve o áudio; os trechos recebem pontuação e são selecionados sem sobreposição.
4. O FFmpeg gera previews no formato escolhido. Em `9:16` e `1:1`, o sistema tenta acompanhar rostos; sem as dependências ou detecções adequadas, usa o recorte padrão.
5. A exportação pode queimar legendas ASS no arquivo MP4.

As durações aceitas para os cortes dependem do formato:

| Formato | Opções de duração |
|---|---|
| `9:16` | 20–40 s, 40–60 s ou 60–80 s |
| `1:1` | 40–60 s, 60–80 s ou 80–100 s |
| `16:9` | 30–50 s, 50–110 s ou 110–180 s |

## API

As rotas de vídeo usam o prefixo `/api/jobs`. Rotas marcadas como autenticadas recebem `Authorization: Bearer <token>`.

### Autenticação — `/api/auth`

| Método e rota | Descrição |
|---|---|
| `POST /register` | Cria conta e inicia verificação de e-mail. |
| `POST /verify-email` e `POST /resend-code` | Confirma ou reenvia o código de verificação. |
| `POST /login` | Autentica e retorna um token JWT. |
| `POST /forgot-password`, `POST /verify-reset-code` e `POST /reset-password` | Fluxo de redefinição de senha. |
| `GET /me` | Retorna o perfil do usuário autenticado. |
| `POST /change-password` | Altera a senha autenticada. |
| `PATCH /preferences` | Atualiza tema e notificações. |
| `PATCH /account/username` e `PATCH /account/photo` | Atualiza nome ou foto do perfil. |
| `DELETE /account` | Desativa a conta; o login pode reativá-la durante a janela configurada. |

### Vídeos e jobs — `/api/jobs`

| Método e rota | Descrição |
|---|---|
| `POST /analyze` | Analisa metadados de uma URL do YouTube; autenticação é opcional. |
| `POST /analyze-upload` | Recebe e analisa um vídeo enviado (requer plano pago). |
| `POST /{job_id}/preferences` | Define modo, formato, qualidade e duração dos cortes. |
| `POST /process` | Inicia o pipeline em segundo plano. Corpo: `{"job_id":"..."}`. |
| `GET /status/{job_id}` | Consulta status e progresso. |
| `GET /preview/{job_id}/{index}` | Acessa um preview MP4; o índice começa em zero. |
| `POST /{job_id}/export` | Exporta o corte selecionado com ou sem legendas. |
| `GET /` e `GET /{job_id}` | Lista jobs ou consulta um job (autenticados). |
| `GET /{job_id}/video` e `GET /{job_id}/download` | Acessa ou baixa o vídeo original (download restrito por plano). |
| `DELETE /{job_id}` | Remove job e arquivos associados. |
| `POST /{job_id}/quality`, `POST /{job_id}/quality/confirm` | Consulta ou confirma nova qualidade do download. |
| `POST /{job_id}/format`, `POST /{job_id}/create/manual`, `POST /{job_id}/create/ai` | Define formato ou modo de criação. |

Para exportar, envie `job_id`, `short_index` e, opcionalmente, `with_subtitles` e `subtitle_config` para `POST /api/jobs/{job_id}/export`. A resposta é o arquivo MP4.

### Planos, fontes e sistema

| Método e rota | Descrição |
|---|---|
| `GET /api/billing/plans` | Lista os planos configurados. |
| `POST /api/billing/checkout-summary` e `POST /api/billing/credits/quote` | Consulta resumo de checkout ou preço de pacote de créditos (autenticados). |
| `POST /api/billing/create-checkout` | Retorna o resumo; o pagamento ainda não está integrado (`payment_ready: false`). |
| `GET /api/billing/watermark-addon` | Consulta o adicional de remoção de marca d'água (autenticado). |
| `GET /api/fonts` e `POST /api/fonts/upload` | Lista fontes e recebe arquivos `.ttf`/`.otf`. |
| `GET /api/health` | Verifica dependências, estado do sistema e disponibilidade de cookies. |
| `GET /api/system` | Retorna métricas básicas do processo e da máquina. |

## Dados e operação

- O banco é SQLite local (`shortsai.db`); arquivos enviados, originais e resultados ficam no disco local.
- Jobs de visitantes não autenticados ficam apenas em memória e são perdidos se o processo reiniciar.
- A limpeza automática remove diretórios em `outputs/` com mais de seis horas. O prazo lógico do job é de 48 horas, mas os arquivos podem desaparecer antes desse prazo.
- O middleware limita requisições por IP e pode responder `429`; também pode responder `503` quando CPU ou memória ultrapassam o limite de saúde configurado.
- Configure CORS, segredos, SMTP, armazenamento e execução de processos de acordo com seu ambiente antes de expor o serviço à internet.

## Limitações conhecidas

- O checkout está apenas preparado para exibir preços e resumos; não processa pagamentos.
- O código da rota `POST /api/jobs/{job_id}/create/ai` sinaliza o início da criação, mas o pipeline completo é iniciado por `POST /api/jobs/process`.
- O `Dockerfile` e o `Docker-compose.yml` presentes não correspondem à estrutura atual: o Compose espera diretórios `backend/` e `frontend/`, que não existem neste repositório, e a imagem não copia todos os módulos Python. Use a execução local acima; o fluxo Docker precisa ser alinhado antes de ser utilizado.
- `tests/conftest.py` apaga o `shortsai.db` da raiz ao carregar. Não execute os testes contra um banco com dados que queira preservar; use uma cópia descartável do projeto.