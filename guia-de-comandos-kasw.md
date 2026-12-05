# Guia de Comandos — `./kasw` (`kas`)

O script `./kasw` é um *wrapper* para o `kas` que configura automaticamente `KAS_WORK_DIR`, `KAS_BUILD_DIR`, `DL_DIR` e `SSTATE_DIR` antes de repassar os argumentos diretamente ao `kas`. Portanto, **todos os subcomandos e opções do `kas` funcionam com `./kasw`**.

Execute os comandos sempre a partir da raiz do repositório `~/meta-custom-rt/`.

---

## 1. Comandos Principais de Build e Ambiente

### `build` — Compilar a imagem ou receitas específicas

Clona/atualiza as camadas, gera `local.conf` e `bblayers.conf` e executa o BitBake.

```bash
# Compila o target padrão definido no manifesto (core-image-minimal)
./kasw build kas/colibri-imx6-rt.yml

# Compila uma receita ou imagem específica sem alterar o .yml
./kasw build kas/colibri-imx6-rt.yml --target virtual/kernel

# Executa uma tarefa específica do BitBake em uma receita
./kasw build kas/colibri-imx6-rt.yml --target virtual/kernel --task compile

# Repassa argumentos extras diretamente ao BitBake (após --)
./kasw build kas/colibri-imx6-rt.yml -- -k
```

### `checkout` — Preparar camadas e arquivos de configuração (sem compilar)

Ideal para baixar os repositórios e inspecionar `local.conf` / `bblayers.conf` antes de iniciar um build longo.

```bash
./kasw checkout kas/colibri-imx6-rt.yml

# Atualiza as camadas para os commits mais recentes das branches (ignora estado local)
./kasw checkout --update kas/colibri-imx6-rt.yml

# Força o checkout descartando alterações locais não commitadas nas camadas externas
./kasw checkout --force-checkout kas/colibri-imx6-rt.yml
```

### `shell` — Abrir terminal interativo com o ambiente BitBake carregado

Carrega o `oe-init-build-env` automaticamente dentro de `KAS_BUILD_DIR`.

```bash
# Abre o shell interativo do BitBake
./kasw shell kas/colibri-imx6-rt.yml

# Executa um comando único dentro do ambiente BitBake e sai
./kasw shell kas/colibri-imx6-rt.yml -c "bitbake -e virtual/kernel | grep ^PREFERRED_PROVIDER"

# Abrir o menuconfig do kernel
./kasw shell kas/colibri-imx6-rt.yml -c "bitbake -c menuconfig virtual/kernel"

# Usar devtool para modificar uma receita
./kasw shell kas/colibri-imx6-rt.yml -c "devtool modify linux-toradex-upstream-rt"
```

---

## 2. Versionamento, Lockfiles e Auditoria

### `lock` — Gerar ou atualizar o arquivo `.lock.yml`

Trava o hash SHA-1 exato de cada camada externa para garantir builds 100% reprodutíveis.

```bash
# Gera kas/colibri-imx6-rt.lock.yml com os commits atuais
./kasw lock kas/colibri-imx6-rt.yml

# Atualiza o lockfile buscando os commits mais recentes das branches configuradas
./kasw lock --update kas/colibri-imx6-rt.yml
```

### `dump` — Exportar a configuração final resolvida

Útil para depuração, auditoria de *releases* ou para conferir como múltiplos arquivos `.yml` foram mesclados.

```bash
# Exibe o manifesto final resolvido no terminal
./kasw dump kas/colibri-imx6-rt.yml

# Exporta um snapshot completo com todos os commits resolvidos (para arquivar na release)
./kasw dump --resolve-refs --resolve-local kas/colibri-imx6-rt.yml > release-snapshot.yml

# Exporta no formato JSON
./kasw dump --format json kas/colibri-imx6-rt.yml
```

### `for-all-repos` — Executar um comando em todas as camadas

Roda o comando especificado dentro de cada repositório gerenciado pelo manifesto.

```bash
# Lista o hash SHA-1 atual de todas as camadas
./kasw for-all-repos kas/colibri-imx6-rt.yml 'git rev-parse HEAD'

# Verifica se há arquivos modificados em alguma camada
./kasw for-all-repos kas/colibri-imx6-rt.yml 'git status -s'

# Exibe a branch e o último commit de cada repositório
./kasw for-all-repos kas/colibri-imx6-rt.yml 'git log -1 --oneline'
```

### `diff` — Comparar duas configurações ou lockfiles

Compara as diferenças efetivas entre dois manifestos (ou entre dois estados/arquivos).

```bash
./kasw diff kas/colibri-imx6-rt.yml kas/outro-manifesto.yml
```

---

## 3. Limpeza de Artefatos e Caches

> **Atenção:** Comandos de limpeza profunda (`cleansstate`, `cleanall` e `purge`) removem caches reutilizáveis e podem exigir recompilação ou redownload completo.

```bash
# Remove apenas o diretório tmp/ (mantém downloads e sstate-cache intactos)
./kasw clean kas/colibri-imx6-rt.yml

# Remove tmp/ e o sstate-cache
./kasw cleansstate kas/colibri-imx6-rt.yml

# Remove tmp/, sstate-cache e downloads
./kasw cleanall kas/colibri-imx6-rt.yml

# Remove todo o conteúdo gerenciado (incluindo camadas clonadas em layers/)
./kasw purge kas/colibri-imx6-rt.yml
```

---

## 4. Interface Interativa (`menu`)

Caso o projeto utilize arquivos `Kconfig` para seleção interativa de máquina, distro ou recursos:

```bash
./kasw menu
```

---

## 5. Opções Globais e Depuração

Podem ser usadas antes do subcomando para obter ajuda, versão ou logs detalhados:

```bash
# Verificar a versão do kas em uso
./kasw --version

# Listar todos os subcomandos disponíveis
./kasw --help

# Ver a ajuda específica de um subcomando (ex.: build)
./kasw build --help

# Executar com nível de log detalhado (debug, info, warning, error)
./kasw -l debug checkout kas/colibri-imx6-rt.yml
```

---

## 6. Combinação de Manifestos e Sobrescrita de Variáveis

### Combinar múltiplos arquivos `.yml`

Separe os arquivos por `:` para empilhar configurações (por exemplo, um manifesto base + um manifesto de debug):

```bash
./kasw build kas/colibri-imx6-rt.yml:kas/debug.yml
```

### Sobrescrever caminhos do `kasw` pontualmente

Como o script `kasw` usa valores padrão com `${VAR:-padrao}`, você pode sobrescrever qualquer variável apenas para uma execução:

```bash
# Testar em um diretório de trabalho temporário
KAS_WORK_DIR=/tmp/kas-teste ./kasw checkout kas/colibri-imx6-rt.yml

# Compilar em uma pasta de build separada mantendo o mesmo cache
KAS_BUILD_DIR=~/yocto-kas-work/build-teste ./kasw build kas/colibri-imx6-rt.yml
```