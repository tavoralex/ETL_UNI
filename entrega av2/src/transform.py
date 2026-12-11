import pandas as pd
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window

class Transform:
    def transform_data(self, csv_1: pd.DataFrame, csv_2: pd.DataFrame) -> pd.DataFrame:
        spark = (
            SparkSession.builder
            .appName("MappenTransformSilver")
            .getOrCreate()
        )

        df_1 = spark.createDataFrame(csv_1)
        df_2 = spark.createDataFrame(csv_2)

        df_1_transformacao = df_1.withColumn(
            "dia_semana",
            F.when(F.dayofweek("data") == 1, "Domingo")
            .when(F.dayofweek("data") == 2, "Segunda-feira")
            .when(F.dayofweek("data") == 3, "Terça-feira")
            .when(F.dayofweek("data") == 4, "Quarta-feira")
            .when(F.dayofweek("data") == 5, "Quinta-feira")
            .when(F.dayofweek("data") == 6, "Sexta-feira")
            .when(F.dayofweek("data") == 7, "Sábado")
        )
        
        df_2_preparado = (
            df_2
            .withColumn("data", F.to_date("inicio_hora"))
            .withColumn("horario", F.date_format("inicio_hora", "HH:mm:ss"))
            .drop("inicio_hora")
        )

        horario_pico = Window.partitionBy("data").orderBy(F.col("kw").desc(), F.col("horario").asc())

        df_2_final = (
            df_2_preparado
            .withColumn("rank", F.row_number().over(horario_pico))
            .filter(F.col("rank") == 1)
            .select(
                "data",
                F.col("kw").alias("pico_kw"),
                F.col("horario").alias("pico_horario")
            )
        )
        
        """Junção dos dataframes"""
        df_final = df_1_transformacao.join(df_2_final, on="data", how="left")

        csv_resultado = df_final.toPandas()
        spark.stop()
        
        return csv_resultado