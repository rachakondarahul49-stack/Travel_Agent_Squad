# Host Travel Tutor on Hugging Face Spaces (with login)

About 15 minutes, all in the browser. You never need to paste a key into a chat:
keys only go into the **Secrets** boxes on Hugging Face and GitHub.

## What you get
- A public web address like `https://<your-hf-username>-travel-tutor.hf.space`.
- A sign-in page. Visitors create an account (username + password) and only then see the planner
  and the REST API (`/docs`). Passwords are stored only as salted scrypt hashes in your Supabase
  database (table `tt_users`, with row level security on so Supabase's public API can't read it).
- Every merge to `main` on GitHub updates the Space automatically.

## 1. Create the Space
1. Go to https://huggingface.co/join and make a free account (skip if you have one).
2. Go to https://huggingface.co/new-space.
3. **Space name**: `travel-tutor`. **License**: leave empty or pick MIT.
4. **Select the Space SDK**: click **Gradio**, template **Blank**.
5. **Space hardware**: **ZeroGPU · Free** (free accounts can't pick CPU basic for Gradio Spaces any more;
   `app.py` has an unused `@spaces.GPU` function so the app starts there).
6. Visibility: **Public** (a private Space makes your reviewer log in to Hugging Face too; our own login protects the app).
7. Click **Create Space**. Leave the page it opens; we'll fill it from GitHub.

## 2. Add the secrets to the Space
On the Space page: **Settings** (top right) → scroll to **Variables and secrets**.

Click **New secret** for each of these. Copy the values from your own `.env` file on your laptop.

| Name | Value |
| --- | --- |
| `GEMINI_API_KEY` | your Gemini key (use a **new** key if the old one was ever shared) |
| `DATABASE_URL` | your Supabase pooler URI (port 6543), same as in `.env` |
| `SESSION_SECRET` | any long random text, e.g. mash the keyboard for 40 characters. Keeps people signed in when the Space restarts |
| `SIGNUP_CODE` | optional: an invite code, e.g. `IBT2026`. If set, sign-up asks for it, so strangers can't make accounts |

Then click **New variable** (not secret) for: `GEMINI_EMBED_MODEL` = `gemini-embedding-2`.

## 3. Make a Hugging Face token for GitHub
1. Go to https://huggingface.co/settings/tokens → **Create new token**.
2. Click the **Write** tab, name it `github-deploy`, click **Create token**.
3. Click **Copy**. Don't close the tab yet.

## 4. Give GitHub the token
1. Open https://github.com/rachakondarahul49-stack/Travel_Agent_Squad/settings/secrets/actions
2. **New repository secret** → Name `HF_TOKEN`, Secret: paste the token → **Add secret**.
3. Only if your Space is not `rahulsunny6/travel-tutor`: click the **Variables** tab → **New repository variable**
   → Name `HF_SPACE`, Value `<your-hf-username>/<space-name>` → **Add variable**.

## 5. Deploy
1. Open https://github.com/rachakondarahul49-stack/Travel_Agent_Squad/actions/workflows/deploy-space.yml
2. Click **Run workflow** → **Run workflow** (green). Wait for the green tick (about 30 seconds).
3. Go back to your Space. It shows **Building**, then **Running** (3 to 5 minutes the first time).
   If it says **Runtime error**, open the **Logs** tab and send the last lines (they never contain your keys).

After this, every merge to `main` redeploys by itself.

## 6. Use it
- Open `https://<your-hf-username>-travel-tutor.hf.space` (the direct address works best,
  especially in Safari; it's also under the Space's **⋮** menu → **Embed this Space**).
- Click **Create an account**, pick a username and password, and you're in.
- For the review: create an account for your instructor beforehand, or share the invite code.
- Free Spaces go to sleep after about 2 days without visitors. Open the page a few minutes before
  the demo; it wakes up by itself.

## Running locally
`python app.py` works the same way: open http://localhost:7860 and create an account. Without
`DATABASE_URL` accounts are kept in `.data/users.sqlite3` on your laptop.

## REST API with login
Sign in once in the browser, then `/docs` works in the same browser. From a script:
```python
import httpx
c = httpx.Client(base_url="https://<your-hf-username>-travel-tutor.hf.space")
c.post("/login", data={"username": "rahul", "password": "..."})
print(c.post("/chat", json={"thread_id": "t1", "message": "Hyderabad to Goa on 10 Jan for 3 days, 2 people, 40k"}).json())
```
Each user's `thread_id`s are private to them.
