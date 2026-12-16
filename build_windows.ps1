# Baut SchwarzWerk.exe (Ordner dist\SchwarzWerk). Einmalig auf einem Windows-PC mit Internet ausführen.
# Die fertige EXE arbeitet danach komplett offline.
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\pip install -r requirements.txt pyinstaller
.\.venv\Scripts\python -m spacy download de_core_news_md
.\.venv\Scripts\python tools\make_icon.py SchwarzWerk.ico
.\.venv\Scripts\pyinstaller --noconfirm --windowed --name SchwarzWerk --icon SchwarzWerk.ico `
  --collect-all de_core_news_md --collect-data spacy --collect-submodules spacy `
  --collect-all thinc --collect-all blis --collect-all srsly --collect-all cymem --collect-all preshed `
  --add-data "tessdata;tessdata" `
  --add-data "schwarzwerk/assets;schwarzwerk/assets" `
  run.py
Write-Host "Fertig: dist\SchwarzWerk\SchwarzWerk.exe"
