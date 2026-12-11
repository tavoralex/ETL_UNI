# Pipeline MAPEN — do dado público ao banco

Pipeline de dados (ETL) do projeto **MAPEN** (Monitoramento e Análise de Perdas
Energéticas na Rede). Ela leva um dado **real e público** de consumo de energia até uma
tabela **Silver** gravada em dois bancos: um SQLite local e um PostgreSQL na nuvem
(Neon). As etapas são as classes `Extract`, `Transform` e `Load` em `src/`, orquestradas
por um flow do Prefect em `orchestrate_prefect.py`.

**Disciplina:** BD2026.1 — Banco de Dados (CESAR School), Grupo 3

## Estrutura do repositório

```
.
├── orchestrate_prefect.py   # flow do Prefect: ponto de entrada da pipeline
├── src/
│   ├── extract.py           # Extract: lê os CSVs com pandas
│   ├── transform.py         # Transform: dia da semana + pico horário, em PySpark
│   └── load.py              # Load: grava a Silver no SQLite e no Neon
├── dados/
│   ├── base_diaria.csv      # 672 linhas (8 ativos × 84 dias)
│   ├── base_horaria.csv     # 16.128 linhas (8 ativos × 84 dias × 24 h)
│   └── dicionario.md        # dicionário de dados e origem
├── data/                    # o SQLite (mapen.db) é criado aqui (não versionado)
├── docs/
│   ├── Pipeline_MAPEN.pptx                       # slides da apresentação
│   └── Roteiro_Apresentacao_Pipeline_MAPEN.pdf   # roteiro (5 pessoas, 20–30 min)
├── requirements.txt
└── .env.example             # modelo do .env com a DATABASE_URL do Neon
```

## O caminho do dado

```
 Fonte pública              Recorte (feito uma vez)     Pipeline orquestrada pelo Prefect
┌──────────────────┐      ┌──────────────────────┐     ┌─────────┐   ┌───────────┐   ┌──────────────────────┐
│ CU-BEMS          │      │ 8 ativos, 84 dias    │     │ Extract │   │ Transform │   │ Load                 │
│ figshare         │ ───▶ │ base_diaria.csv      │ ──▶ │ pandas  │──▶│ PySpark   │──▶│ SQLite  data/mapen.db│
│ 2018Floor2.csv   │      │ base_horaria.csv     │     │         │   │           │   │ Neon    (PostgreSQL) │
│ (1 linha/minuto) │      │ (pasta dados/)       │     └─────────┘   └───────────┘   └──────────────────────┘
└──────────────────┘      └──────────────────────┘           tabela Silver: base_diaria (672 linhas, 10 colunas)
```

| Etapa | Onde | Entrada | Saída |
|---|---|---|---|
| Fonte | figshare (CU-BEMS) | `2018Floor2.csv`, ~41 MB, potência por minuto de 24 equipamentos | — |
| Recorte | feito uma vez, salvo em `dados/` | minutos de 8 ativos, 09/09 a 01/12/2018 | `base_diaria.csv` (672 linhas) e `base_horaria.csv` (16.128 linhas) |
| Extract | `src/extract.py` | os dois CSVs | dois `pandas.DataFrame` |
| Transform | `src/transform.py` | 672 + 16.128 linhas | 672 linhas, 10 colunas |
| Load | `src/load.py` | DataFrame final | tabela `base_diaria` no SQLite e no Neon |

**Camadas.** Não há camada Bronze em banco: os CSVs fazem esse papel. A tabela
`base_diaria` gravada nos dois bancos é a camada **Silver**.

## Fonte de dados (API / dado público)

- **CU-BEMS** (Chulalongkorn University Building Energy Management System), andar 2,
  Bangkok, 2018. Pipattanasomporn et al., 2020, *Scientific Data* 7:241.
  Licença **CC BY 4.0**. DOI: <https://doi.org/10.6084/m9.figshare.11726517>
  (o arquivo `2018Floor2.csv` tem id 21350166 no figshare).
- O dataset vem do repositório público **figshare**, que oferece download direto e uma
  API REST pública. A pipeline **não chama a API em tempo de execução**: o recorte foi
  feito uma vez e salvo em `dados/`. Campos, unidades e regras estão em
  [`dados/dicionario.md`](dados/dicionario.md).

## Etapas

1. **Extract** (`src/extract.py`): `Extract().extract_csv(caminho)` lê um CSV com
   `pd.read_csv`. A task `extract_base` é chamada uma vez para cada base e registra no
   log quantas linhas leu.
2. **Transform** (`src/transform.py`, PySpark): `Transform().transform_data(df_diaria, df_horaria)`
   - converte os dois DataFrames do pandas em DataFrames do Spark (`spark.createDataFrame`);
   - **base diária**: cria `dia_semana` (Domingo a Sábado) a partir de `F.dayofweek("data")`;
   - **base horária**: separa `inicio_hora` em `data` e `horario` e, com uma função de
     janela (`Window.partitionBy("data")` ordenada por `kw` decrescente e `horario`
     crescente, `row_number() == 1`), acha o pico do dia: `pico_kw` e `pico_horario`;
   - **junção**: `left join` da base diária com o pico, pela coluna `data`;
   - devolve um `pandas.DataFrame` (`toPandas()`) e encerra a sessão Spark.

   Colunas da Silver: `data`, `ativo`, `kwh`, `minutos_validos`, `valido`, `tipo_dia`,
   `feriado`, `dia_semana`, `pico_kw`, `pico_horario`.

   > A janela é particionada só por `data`, então `pico_kw` é o maior valor horário
   > **entre todos os ativos** naquele dia e se repete nas 8 linhas do dia. Para o pico
   > de cada ativo, particione por `["data", "ativo"]` e faça o join pelas duas colunas.
3. **Load** (`src/load.py`, camada Silver), com `df.to_sql(..., if_exists="replace", index=False)`:
   - `load_sqlite`: arquivo local `data/mapen.db` (`sqlite:///data/mapen.db`);
   - `load_neon`: PostgreSQL no Neon, pela URL em `DATABASE_URL`.

   Cada execução recria a tabela: reexecutar não duplica linhas, mas não guarda histórico.

## Orquestração (Prefect)

`orchestrate_prefect.py` define o flow `pipeline-mapen` com quatro tasks:

| Task | Faz | Retries |
|---|---|---|
| `extract_base` | lê um CSV (chamada para a base diária e para a horária) | — |
| `transform_base` | roda o `Transform` em PySpark | — |
| `load_silver_sqlite` | grava `base_diaria` no SQLite | — |
| `load_silver_neon` | grava `base_diaria` no Neon | 2, com 30 s de intervalo |

Com `--serve`, o flow é publicado como deployment `mapen-diario`, agendado pelo cron
`0 6 * * *` (todo dia às 6h, fuso `America/Recife`), com as tags `etl` e `mapen`.

## Bancos

| | SQLite | Neon (PostgreSQL) |
|---|---|---|
| Onde fica | arquivo `data/mapen.db` | nuvem, Postgres serverless |
| Conexão | `sqlite:///data/mapen.db` | `DATABASE_URL` no `.env` (prefixo `postgresql+psycopg2://`) |
| Papel | cópia local para conferência | Silver compartilhada pelo grupo |
| Tabela | `base_diaria` | `base_diaria` |

## Frameworks e bibliotecas

| Biblioteca | Versão | Uso |
|---|---|---|
| pandas | 3.0.6 | leitura dos CSVs e formato trocado entre as tasks |
| PySpark | 4.3.0 | transformação (API de DataFrame, janela, join); exige Java 17+ |
| Prefect | 3.9.1 | flow, tasks, retries, logs e agendamento |
| SQLAlchemy | 2.1.5 | `create_engine` para os dois bancos |
| psycopg2-binary | 2.9.13 | driver do PostgreSQL (Neon) |
| python-dotenv | 1.2.4 | carrega `DATABASE_URL` do `.env` |

## Como executar

Requisitos: **Python ≥ 3.11**, **Java 17+** (o Spark roda na JVM; defina `JAVA_HOME` ou
coloque o `java` no PATH) e um banco no **Neon** (o plano gratuito basta).

```powershell
# 1. clonar e entrar na pasta
git clone <URL_DO_REPOSITORIO>
cd <pasta_do_repositorio>

# 2. ambiente virtual e dependências
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt

# 3. credencial do Neon: copiar o modelo e preencher a DATABASE_URL (o .env não é versionado)
copy .env.example .env                # Linux/macOS: cp .env.example .env

# 4. rodar a pipeline uma vez (sempre a partir da raiz: os caminhos são relativos)
python orchestrate_prefect.py

# 5. opcional: agendar todo dia às 6h
prefect server start                                          # terminal 1, painel em http://127.0.0.1:4200
prefect config set PREFECT_API_URL=http://127.0.0.1:4200/api  # terminal 2
python orchestrate_prefect.py --serve                         # terminal 2
```

Use o prefixo `postgresql+psycopg2://`: com só `postgresql://`, o SQLAlchemy 2.1 tenta
usar o psycopg 3. Mesmo para gravar só no SQLite, a classe `Load` lê `DATABASE_URL` ao
ser criada, então a variável precisa existir.

**Como conferir:** os logs de cada task aparecem no terminal e no painel do Prefect. A
tabela `base_diaria` deve ter **672 linhas e 10 colunas** nos dois bancos:

```powershell
python -c "import sqlite3; c=sqlite3.connect('data/mapen.db'); print(c.execute('select count(*) from base_diaria').fetchone())"
```

## Limitações conhecidas e próximos passos

| Limitação | Próximo passo |
|---|---|
| O pico é do dia, não do ativo | Janela por `data` e `ativo`, e join pelas duas colunas |
| Não há camada Bronze em banco | Guardar o dado bruto (por exemplo, MongoDB) antes da Silver |
| A ingestão parte de CSVs locais | Baixar direto do figshare na task de extract |
| `replace` apaga a carga anterior | Carga incremental, com data de execução |

## Licença dos dados

Os CSVs em `dados/` são derivados do CU-BEMS (Pipattanasomporn et al., 2020), publicado
sob CC BY 4.0. Ao reutilizar, cite a fonte original.
