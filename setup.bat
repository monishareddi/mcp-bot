@echo off
cd /d "%~dp0"
if not exist data\olist\olist_orders_dataset.csv goto :nodata
py -3 -m venv .venv || goto :error
.venv\Scripts\python -m pip install -r requirements.txt || goto :error
echo Loading the data and training the models. This takes a few minutes.
.venv\Scripts\python -m ml.load_data || goto :error
.venv\Scripts\python -m ml.baseline || goto :error
.venv\Scripts\python -m ml.train || goto :error
.venv\Scripts\python -m ml.score || goto :error
.venv\Scripts\python -m assistant demo
pause
exit /b
:nodata
echo Download the Olist dataset from Kaggle and unzip the CSV files into data\olist first.
echo https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
pause
exit /b 1
:error
echo Setup failed. Check that Python 3.11 or newer is installed from python.org.
pause
exit /b 1
