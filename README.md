# Turtle Breakout Scanner

Scans the assets that passed the in-sample and out-of-sample tests and shows which ones have a
breakout today, which are in a trade (with the current stop), and which are near their entry level.

Files: `app.py` (the Streamlit UI), `turtle_core.py` (the rules, tested against the backtest), `requirements.txt`.

## Run locally
    pip install -r requirements.txt
    streamlit run app.py

## Host for free (Streamlit Community Cloud)
1. Create a free GitHub account and a new public repository.
2. Upload `app.py`, `turtle_core.py` and `requirements.txt` to the repository root.
3. Go to share.streamlit.io, sign in with GitHub, click "Create app", choose the repository,
   set the main file to `app.py`, and deploy.
4. You get a public link (https://<name>.streamlit.app). Free apps go to sleep after a period of
   inactivity and wake with a click.

Alternative: a free Hugging Face Space (choose the Streamlit SDK and upload the same files).
