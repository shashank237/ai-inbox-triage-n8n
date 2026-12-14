# Setup guide

Everything here is free. Plan about 45 minutes the first time; most of it is the Google login setup.

## 1. Start n8n on your Mac

n8n 2.x needs **Node.js 24 or newer**. Check with `node -v`.

```bash
# if you use Homebrew
brew install node@24
export PATH="/opt/homebrew/opt/node@24/bin:$PATH"   # add this line to ~/.zshrc to keep it

npx n8n                # first start downloads n8n, takes a few minutes
```

Alternative with Docker Desktop (free for personal use):

```bash
docker volume create n8n_data
docker run -it --rm --name n8n -p 5678:5678 -e GENERIC_TIMEZONE=Europe/Berlin \
  -v n8n_data:/home/node/.n8n docker.n8n.io/n8nio/n8n
```

Open http://localhost:5678 and create the local owner account (it only lives on your Mac).

## 2. Import the workflows

In n8n: **Create workflow → ... menu (top right) → Import from File**. Import
`workflows/inbox-triage.json`, then do the same for `workflows/daily-digest.json`.
Nodes with a red warning still need a credential or a sheet; that is the next steps.

## 3. Groq API key

1. Get a free key at https://console.groq.com/keys (you may already have one).
2. In n8n open the **Groq: extract fields** node → Credential → **Create new credential** (type Header Auth).
3. Name: `Authorization`, Value: `Bearer ` followed by your key (with the space). Save it as "Groq API key".
4. In the Daily digest workflow, select the same credential in **Groq: write summary**.

The key is stored encrypted in n8n's local database, never in this repo.

## 4. Google Sheets and Gmail login (OAuth)

Google needs to know which app is asking for access. You create a free "OAuth client" once; no
billing or credit card is needed.

1. Go to https://console.cloud.google.com, create a new project (e.g. `n8n-inbox`).
2. **APIs & Services → Library**: enable **Google Sheets API**, **Google Drive API** (lets n8n list
   your sheets) and **Gmail API**.
3. **Google Auth Platform** (called "OAuth consent screen" in older menus): click Get started,
   app name `n8n inbox`, your Gmail as support and contact email, audience **External**.
   Then under **Audience → Test users** add your own Gmail address.
4. **Clients → Create client → Web application**. Under *Authorized redirect URIs* add
   `http://localhost:5678/rest/oauth2-credential/callback` (n8n shows this exact URL in the credential dialog).
   Copy the Client ID and Client secret.
5. In n8n, open **Append to sheet** → Credential → Create new (Google Sheets OAuth2 API). Paste the ID
   and secret, click **Sign in with Google**, and accept the warning that the app is unverified (it is your own app).
6. Do the same for **Send email** in the digest workflow (Gmail OAuth2 API) with the same Client ID and secret.

Note: while the Google app is in "Testing" mode, Google logs n8n out after 7 days. If a Google node
says the token expired, open the credential and click Sign in again.

## 5. The Google Sheet

1. Create a new Google Sheet called `Inbox triage`. Rename the first tab to `Requests`.
2. Paste the header row from `docs/sheet-header.csv` into row 1 (or File → Import that file).
3. In **Append to sheet** (triage) and **Read sheet** (digest), choose the document and the `Requests` tab from the lists.
4. Tip for the team: add a filter view on `status = needs_review` and `needs_human = TRUE`.

## 6. Turn it on

1. In **Send email**, replace `CHANGE_ME@example.com` with your own address.
2. Click **Publish** on both workflows.
3. Open the **Request form** node and copy the **Production URL**. Open it in a browser and send a test request.
   A new row should appear in the sheet within a few seconds.
4. To test the digest without waiting for 8:00, open the Daily digest workflow and click **Execute**.

n8n only runs while your Mac is awake and n8n is running. If the Mac sleeps at 8:00 the digest is
skipped that day; click Execute to send it by hand.

## 7. Run the evaluation

With the Inbox triage workflow published:

```bash
python3 scripts/run_eval.py --limit 3   # quick check first
python3 scripts/run_eval.py             # all 40 emails, about 7 minutes
```

Results are printed and saved to `eval/results/`. Eval rows are written to the sheet too, with
`eval_id` filled in; the digest ignores them, and you can delete them from the sheet afterwards.

Groq's free tier for `openai/gpt-oss-120b` allows about 8,000 tokens per minute and 200,000 per day.
One full run uses roughly 40,000 tokens, so you can do a few runs a day. If you hit a limit,
wait a minute, or switch `MODEL` in the **Build LLM request** node to `openai/gpt-oss-20b`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `npx n8n` says the Node version is not supported | Install Node 24 (step 1) and open a new terminal. |
| Eval script: connection refused | n8n is not running, or the workflow is not published. |
| Eval script: 404 | The workflow is not published (the production webhook only exists when published). |
| Rows with `LLM call failed ... 429` | Groq rate limit. Run the eval again later or raise `--delay`. |
| Google node: token expired | Open the credential and sign in again (see note in step 4). |
