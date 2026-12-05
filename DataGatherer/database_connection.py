import os

import pyodbc
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    server = os.environ.get("DB_SERVER", "localhost")
    database = os.environ.get("DB_NAME", "MarketData")
    user = os.environ.get("DB_USER")
    password = os.environ.get("DB_PASSWORD")

    auth = f"UID={user};PWD={password};" if user and password else "Trusted_Connection=yes;"
    conn_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"{auth}"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)