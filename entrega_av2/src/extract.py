import pandas as pd


class Extract:
    def extract_csv(self, caminho: str) -> pd.DataFrame:
        return pd.read_csv(caminho)
