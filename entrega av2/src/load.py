import os

from dotenv import load_dotenv
from sqlalchemy import create_engine

load_dotenv()


class Load:
    def __init__(self):
        self.access_neon = os.getenv("DATABASE_URL")
        self.engine = create_engine(self.access_neon)

    def load_sqlite(self, df, nome_tabela):
        engine = create_engine("sqlite:///data/mapen.db")
        df.to_sql(nome_tabela, engine, if_exists="replace", index=False)
        engine.dispose()
        print(f"Dados salvos no SQLite com sucesso na tabela '{nome_tabela}'!")

    def load_neon(self, df, nome_tabela):
        df.to_sql(nome_tabela, self.engine, if_exists="replace", index=False)
        self.engine.dispose()
        print(f"Dados salvos no Neon com sucesso na tabela '{nome_tabela}'!")
