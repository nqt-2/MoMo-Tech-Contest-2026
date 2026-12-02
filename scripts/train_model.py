import pandas as pd
import numpy as np

data = pd.read_csv("data/train_fraud.csv")
print(data.head(10))
print(data.describe())
def check_data(data: pd.DataFrame) -> bool:
    pass