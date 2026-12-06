# meta-custom-rt

Camada Yocto Project (*Scarthgap*) para o SoM **Toradex Colibri iMX6 DualLite** (`colibri-imx6`) configurada com kernel Real-Time **PREEMPT_RT** (`linux-toradex-upstream-rt`), bootloader `u-boot-toradex` e gerenciamento reprodutível de builds via **kas**.

## Características Principais

* **Hardware alvo:** `colibri-imx6` (suporte *mainline BSP*).
* **Kernel:** `linux-toradex-upstream-rt` com isolamento da CPU 1 para tarefas críticas de tempo real (`isolcpus=domain,managed_irq,1 nohz_full=1 rcu_nocbs=1 irqaffinity=0`).
* **Bootloader:** `u-boot-toradex` (`SPL` e `u-boot.img` copiados na partição de boot).
* **Device Trees incluídos:** `imx6dl-colibri-eval-v3.dtb` e `imx6dl-colibri-aster.dtb`.
* **Ferramentas de teste RT:** `rt-tests` e `stress-ng`.
* **Formato de imagem:** `.wic` e `.wic.gz` prontos para gravação em cartão SD.

---

## Pré-requisitos

* Dependências padrão de host do Yocto Project (Scarthgap).
* **kas versão 4.4 ou superior** instalado via ambiente virtual Python (`venv`).

> **Nota:** Não utilize o pacote `kas` dos repositórios padrão do Ubuntu (`apt`), pois ele instala a versão `2.6.3`, que é incompatível com `header: version: 14`, chaves `branch`/`commit` e arquivos `.lock.yml`.

Caso ainda não tenha o `kas` atualizado no host:

```bash
python3 -m venv ~/.venvs/kas
~/.venvs/kas/bin/pip install --upgrade pip kas
mkdir -p ~/.local/bin
ln -sf ~/.venvs/kas/bin/kas ~/.local/bin/kas
```

---

## Estrutura de Diretórios

Para manter este repositório Git limpo, o wrapper `kasw` isola os clones das camadas externas e os arquivos de compilação em um diretório de trabalho separado:

* **`~/meta-custom-rt/`** *(este repositório — versionado)*: receitas customizadas, configurações da camada, script `kasw` e manifestos em `kas/`.
* **`~/yocto-kas-work/`** *(diretório de trabalho — não versionado)*: camadas externas clonadas em `layers/` e arquivos gerados em `build/`.

---

## Como Usar o `./kasw`

O script `./kasw` é um wrapper para o `kas` que garante o `PATH` correto e configura automaticamente as variáveis `KAS_WORK_DIR`, `DL_DIR` e `SSTATE_DIR` sem precisar exportá-las em cada terminal.

Execute os comandos sempre a partir da raiz de `~/meta-custom-rt`:

### 1. Clonar camadas e gerar `local.conf` / `bblayers.conf`

```bash
./kasw checkout kas/colibri-imx6-rt.yml
```

### 2. Compilar a imagem completa

```bash
./kasw build kas/colibri-imx6-rt.yml
```

### 3. Abrir um shell interativo do BitBake (para comandos manuais ou `devtool`)

```bash
./kasw shell kas/colibri-imx6-rt.yml
```

Dentro do shell, você pode rodar comandos diretos como `bitbake -c menuconfig virtual/kernel` ou `bitbake -e <receita>`.

### 4. Sobrescrever variáveis pontualmente

Se precisar testar um build em um diretório temporário sem editar o `kasw`:

```bash
KAS_WORK_DIR=/tmp/kas-teste ./kasw checkout kas/colibri-imx6-rt.yml
```

---

## Artefatos Gerados

Após o término do `./kasw build`, as imagens, DTBs e arquivos de bootloader ficam disponíveis em:

```text
~/yocto-kas-work/build/tmp/deploy/images/colibri-imx6/
```

---

## Versionamento e Releases (Reprodutibilidade)

O arquivo `kas/colibri-imx6-rt.lock.yml` trava o hash SHA-1 exato de cada camada externa e é aplicado automaticamente pelo `kas`.

### Criar uma nova versão da distro

1. Atualize a variável `DISTRO_VERSION` em `kas/colibri-imx6-rt.yml` (ex.: `"1.1.0"`).
2. *(Opcional)* Se desejar atualizar as camadas externas para os commits mais recentes das *branches*, execute:

   ```bash
   ./kasw lock --update kas/colibri-imx6-rt.yml
   ```
3. Compile e valide a imagem:

   ```bash
   ./kasw build kas/colibri-imx6-rt.yml
   ```
4. Versione as alterações, o lockfile atualizado e crie a tag anotada:

   ```bash
   git add kas/ recipes-*/ conf/
   git commit -m "release: v1.1.0"
   git tag -a v1.1.0 -m "Release v1.1.0 Colibri iMX6 PREEMPT_RT"
   git push origin main --follow-tags
   ```

### Recriar uma versão antiga (Rollback / Hotfix)

```bash
git checkout v1.0.0
./kasw build kas/colibri-imx6-rt.yml
```

---

## Avisos Importantes sobre Cache (`DL_DIR` e `SSTATE_DIR`)

Por padrão, o `kasw` reaproveita os caches do workspace anterior em:

* `DL_DIR`: `~/poky/build-colibri-rt/downloads`
* `SSTATE_DIR`: `~/poky/build-colibri-rt/sstate-cache`

**Antes de apagar a pasta `~/poky` antiga**, mova essas duas pastas para um local definitivo (por exemplo, `~/yocto-cache/downloads` e `~/yocto-cache/sstate-cache`) e atualize os caminhos correspondentes dentro do script `kasw` para não perder o cache de compilação.
