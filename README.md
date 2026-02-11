
How to run this project


# 1) পুরনো virtual environment (.env / venv) delete করো

# macOS / Linux
rm -rf .env
# or
rm -rf venv

# Windows (PowerShell)
Remove-Item -Recurse -Force .env
# or
Remove-Item -Recurse -Force venv


# 2) নতুন virtual environment তৈরি করো

python -m venv .env


# 3) environment activate করো

# macOS / Linux
source .env/bin/activate

# Windows
.env\Scripts\activate


# 4) Python / pip আপডেট (recommended)

python -m pip install --upgrade pip


# 5) requirements.txt install করো

pip install -r requirements.txt

# Run this project
export ALLOW_NET_DOWNLOAD=1 export PYTHONPATH="$(pwd)" 
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload




# if it not works then 

# 1) আগে নিশ্চিত হও env active আছে
source .env/bin/activate      # macOS/Linux
# or
.env\Scripts\activate         # Windows


# 2) pandas install করো
pip install pandas


# 3) safe side এ সব dependency install করো আবার
pip install -r requirements.txt


# 4) server আবার run করো
uvicorn backend.main:app --reload
