import sys

import pandas as pd
from prefect import flow, get_run_logger, task
from prefect.schedules import Cron

from src.extract import Extract
from src.load import Load
from src.transform import Transform


@task
def extract_base(arquivo: str) -> pd.DataFrame:
    """Lê uma base do MAPEN (arquivo local, sem retries)."""
    logger = get_run_logger()
    df = Extract().extract_csv(arquivo)
    logger.info("Dados extraídos de %s: %d linha(s)", arquivo, len(df))
    return df


@task
def transform_base(df_1: pd.DataFrame, df_2: pd.DataFrame) -> pd.DataFrame:
    """As bases já chegam tratadas. Transforma e cruza as bases usando PySpark."""
    logger = get_run_logger()
    df = Transform().transform_data(df_1, df_2)
    logger.info("Dados transformados: %d linha(s)", len(df))
    return df

@task
def load_silver_sqlite(df: pd.DataFrame, nome_tabela: str) -> None:
    """Camada Silver local: SQLite (data/mapen.db)."""
    logger = get_run_logger()
    Load().load_sqlite(df, nome_tabela)
    logger.info("Dados salvos na camada Silver local (tabela %s)", nome_tabela)


@task(retries=2, retry_delay_seconds=30)
def load_silver_neon(df: pd.DataFrame, nome_tabela: str) -> None:
    """Camada Silver na nuvem: Postgres/Neon."""
    logger = get_run_logger()
    Load().load_neon(df, nome_tabela)
    logger.info("Dados salvos na camada Silver nuvem (tabela %s)", nome_tabela)


@flow(name="pipeline-mapen", log_prints=True)
def pipeline_mapen(
    arquivo_diaria: str = "dados/base_diaria.csv",
    arquivo_horaria: str = "dados/base_horaria.csv",
    tabela_silver: str = "base_diaria",
) -> None:
    """Pipeline completa: CSVs -> Transformação PySpark -> Silver (SQLite + Neon)."""
    logger = get_run_logger()
    logger.info("Iniciando pipeline MAPEN")

    bruto_diaria = extract_base(arquivo_diaria)
    bruto_horaria = extract_base(arquivo_horaria)

    df_final = transform_base(bruto_diaria, bruto_horaria)

    load_silver_sqlite(df_final, tabela_silver)
    load_silver_neon(df_final, tabela_silver)

    logger.info("Pipeline concluída com sucesso")


if __name__ == "__main__":
    if "--serve" in sys.argv:
        pipeline_mapen.serve(
            name="mapen-diario",
            schedules=[Cron("0 6 * * *", timezone="America/Recife")],
            tags=["etl", "mapen"],
        )
    else:
        pipeline_mapen()
