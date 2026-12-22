# CONTEXT.md

Ultima atualizacao: migracao da interface para pywebview, v1.7.0.

## O que e

App desktop que importa, em lote, hosts de camera de CFTV para o Zabbix 6.4 a
partir de uma planilha `.xlsx` ou `.csv`. Usado por quem administra os cameras e
precisa criar os hosts no Zabbix sem digitar um por um. A interface e pywebview
(frontend HTML/CSS/JS local sobre o WebView2) e o
transporte e a API JSON-RPC do Zabbix (`api_jsonrpc.php`).

O app e o unico ponto de entrada do projeto. Nao existe linha de comando.

## Mapa do codigo

- `zabbix_importer.py` - core. Cliente da API, dataclasses
  (`CameraRecord`, `ImportOptions`, `ZabbixApiError`), funcoes puras de
  normalizacao e montagem do host, classificacao de erro e escrita de relatorios.
- `app/web_main.py` - entrada do app (`python -m app.web_main`): servidor HTTP
  local efemero + janela pywebview sobre `app/web/`.
- `app/web_bridge.py` - ponte JS<->Python (`Api` exposta ao JS) e `WebSession`,
  dono da sessao do Zabbix em threads; eventos voltam via `App.emit`.
- `app/web/` - frontend (HTML/CSS/JS puro, sem build): login, casca,
  importacao, toasts e temas, com os tokens de `app/ui/tokens.py` (Qt removido)
  traduzidos para variaveis CSS.
- `app/spreadsheet.py` - leitura/validacao da planilha e geracao do modelo.
- `app/paths.py` - caminhos no codigo-fonte e no `.exe`.
- `app/preferences.py` - tema lembrado entre execucoes (`ui_preferences.json`).
- `consolidate.py` - resumo de varios relatorios JSON.

O core e importado pela UI como `import zabbix_importer as core`. `ImportOptions`
mora no core; a ponte (`app/web_bridge.py`) monta a instancia a partir das
opcoes vindas do JS.

## Decisoes de arquitetura

**`user.logout` nunca e chamado.** O token expira sozinho pelo timeout de sessao
do servidor. Fechar a conexao HTTP (`ZabbixApiClient.close`) nao invalida o token,
entao fechar o app ou clicar em "Sair" nao desloga o usuario do Zabbix. Ha teste
em `tests/test_importer.py::TestClientRequest::test_close_nao_chama_user_logout`.

**Um `host.create` por host, em vez de `host.massadd`.** `host.massadd` seria
atomico, mas um erro derrubaria o lote inteiro e o relatorio perderia o
detalhe linha a linha. Host por host mantem o relatorio honesto: cada linha tem
status e mensagem proprios.

**Pre-consulta com `host.get` antes do lote.** `existing_hosts()` consulta os
nomes tecnicos finais em blocos de 200 (`HOST_GET_CHUNK`) e marca como `exists`
sem gastar chamada de criacao. Falha na pre-consulta nao aborta a importacao - o
lote segue e `classify_api_error` ainda reconhece "already exists" como `exists`
(fallback para corrida entre a consulta e a criacao).

**`inventory_mode=0` (manual), nao `-1` (desabilitado).** Decisao consciente do
dono: o inventario preenchido pela planilha precisa poder ser editado a mao no
Zabbix depois.

**Mapeamento de inventario preserva o comportamento antigo do formulario web**,
inclusive `inventory.type` = modelo (nao fabricante) e `inventory.name` =
fabricante. Parece invertido, mas e o que o Zabbix ja tinha preenchido antes da
migracao; mudar isso mudaria os hosts ja existentes. Nao "corrigir" sem pedido
explicito.

**Erro classificado por codigo JSON-RPC, nao por texto de frontend.** O
`ZabbixApiError` carrega `code`/`message`/`data` do envelope; a classificacao
trabalha em cima disso. Nao ha mais texto de formulario para casar.

**Nomes passam por uma funcao so.** `host_names()` e a fonte unica do nome
tecnico e do nome visivel - log, pre-consulta e payload usam a saida dela, para
log e host nunca divergirem.

**`requests` com TLS verificado.** O servidor alvo tem HTTPS com certificado
valido. Nao adicionar `verify=False`.

**Resolucao por IPv4 (`PREFER_IPV4`), e nao um timeout menor.** O `urllib3` nao
implementa Happy Eyeballs (RFC 8305): percorre os enderecos de `getaddrinfo` em
ordem e espera o SO desistir de cada um. Na rede do escritorio, o IPv6 e
anunciado e nao encaminhado, entao cada IPv6 custa ~21s. Medido no Zabbix de
producao (`howbe.clouditservice.com.br`, 2 IPv6 + 2 IPv4): **42,4s na primeira
conexao e ~170ms nas seguintes** (keep-alive). O login era a unica chamada que
pagia isso, porque e a primeira a abrir o socket.

A mitigacao e `_IPv4Adapter`, montado na `Session` do cliente: ele involve o
envio em `_ipv4_only()`, que descarta `AF_INET6` do `getaddrinfo` e restaura
logo em seguida. Mesmo resultado: **276ms** na primeira chamada. Escolhas
deliberadas:

- Adapter, e nao patch permanente de `socket.getaddrinfo`, para o efeito ficar
  restrito ao trafego do Zabbix. Processo so fala com o Zabbix, entao o efeito
  global seria inofensivo - mas o adapter nao depende dessa suposicao.
- Se a lista nao tiver nenhum IPv4, devolve tudo. So IPv6 continua valendo:
  melhor tentar do que nao conectar.
- **Isto e mitigacao, nao correcao de raiz.** A correcao e na rede (desligar o
  IPv6 do roteador ou arrumar o roteamento do prefixo `2804:`). O app fica rapido
  de qualquer jeito, mas oque o `PREFER_IPV4` esconde e so o diagnostico: se um
  dia der para remover, e porque a rede foi corrigida. Nao aumentar o `timeout`.

**Endereco padrao e a raiz do dominio.** A API responde em
`https://howbe.clouditservice.com.br/api_jsonrpc.php` (retorna `6.4.21`); o
caminho `/zabbix/api_jsonrpc.php` responde **404**. O Zabbix esta instalado na
raiz, sem subdiretorio, mesmo com o frontend em `/zabbix.php?action=...`. Duas
coisas decorrem disso: `DEFAULT_URL` em `app/web_bridge.py` e a raiz (nao
`http://localhost/zabbix`, que nunca funcionou aqui - nada escuta em
`localhost:80`, e o login falhava com `WinError 10061` antes de qualquer
chamada de API), e ao depurar URL de Zabbix a resposta 404 em `/zabbix/...`
significa endereco errado, nao API fora do ar.

**Importacao em thread dedicada.** A `WebSession` roda login, listagens e
importacao em threads proprias e empurra resultados como eventos
(`window.App.emit`) para o JS, para uma importacao longa nao travar a
interface. O cancelamento e por flag, checada entre linhas. Eventos
emitidos antes de o JS chamar `api.ready()` ficam enfileirados no
`EventSink` e descarregam na abertura.

**Prefixo de relatorio `zabbix-import-`.** `REPORT_PREFIX` no core. O
`consolidate.py` le tambem o prefixo legado `zabbix-web-import-` para o
historico anterior a migracao continuar contando.

## Armadilhas conhecidas

- **`beautifulsoup4` foi removido do `requirements.txt`.** Existia so para raspar
  o token CSRF do frontend web. Nao reintroduzir: o transporte agora e JSON-RPC.
- **Dialogos de arquivo do pywebview tem duas pegadinhas.** `file_types` e
  tupla de strings `"Descricao (*.ext;*.ext2)"` (formato do `parse_file_type`
  do pywebview), nao tuplas `(descricao, filtro)` estilo tkinter - com tuplas
  o pywebview levanta `TypeError` antes de abrir e os botoes Baixar/Escolher
  parecem mortos. E o dialogo precisa abrir na thread de UI:
  `_create_file_dialog` em `app/web_bridge.py` marshala via `Invoke` do
  controle nativo, porque as chamadas JS chegam por threads do js_api.
  Teste em `tests/test_web_bridge.py::TestDialogosNaThreadDeUI`.
- **Ao editar o `.spec`, nao excluir modulos stdlib usados por dependencias.**
  `email` (requests/urllib3) e `xml` (openpyxl) ja quebraram o executavel quando
  foram excluidos. Sem Qt: o `.exe` usa o WebView2 do Windows e fica em ~14 MB.
- **O `.spec` aponta para `run_app.py`** e declara `zabbix_importer` em
  `hiddenimports` (o app importa o core da raiz do projeto).
- **`app/paths.py` decide onde gravar** testando escrita de verdade, porque
  `os.access(..., W_OK)` nao e confiavel no Windows. Recurso embutido vem de
  `sys._MEIPASS`; saida gerada (relatorios, log) nunca vai para la.
- **`app/` e a raiz precisam estar no `sys.path`.** Varios modulos fazem
  `sys.path.insert` da raiz antes de `import zabbix_importer as core`, para
  funcionar do codigo-fonte e empacotado.
- **Testes nao tocam a rede.** `TestClientRequest` troca `client._session.post`
  por um `fake_post` e enfileira respostas.

## Como rodar

Testes (126 no total, stdlib `unittest`, sem rede):

```powershell
python -m unittest discover -s tests -v
```

App:

```powershell
python -m app.web_main
```

ou `pythonw run_app.py` (producao, sem console).

Resumo de varias execucoes:

```powershell
python .\consolidate.py
```

Executavel:

```powershell
pip install "pyinstaller>=6,<7"
python -m PyInstaller --clean --noconfirm ImportadorZabbix.spec
```

Instalador (Inno Setup 6):

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" instalador.iss
```

## Versao

Versao em tres lugares, que precisam andar juntas: `version_info.txt`
(metadados do `.exe`), `AppVersion` em `instalador.iss` e `APP_VERSION` em
`app/web_bridge.py` (a versao exibida na barra lateral). O `AppId` do
instalador nao muda entre versoes - e ele que permite atualizar por cima e
desinstalar.