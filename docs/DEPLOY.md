# Deploying the demo (free)

Two free services on [Render](https://render.com/docs/free), built from this repository using `render.yaml`.
Checked on 30 Nov 2026. Hugging Face Docker Spaces were ruled out because creating them now requires a paid plan.

1. Push this repository to GitHub.
2. Sign up at render.com (GitHub sign-in works; no card is needed for free services).
3. **New → Blueprint**, pick the repository. Render reads `render.yaml`.
4. When prompted, enter:
   - `GROQ_API_KEY`: your key (optional; without it cover notes use the template fallback).
   - `BOARD_BASE_URL`: `https://proofapply-board.onrender.com`
5. After the first deploy, open the board service and copy its real URL. If Render added a suffix to the name,
   update `BOARD_BASE_URL` on the `proofapply` service.
6. Open the `proofapply` URL, choose **Try the demo student**, then run **Trust → Run all four**.

## What to expect on the free tier

- A service sleeps after 15 minutes without traffic and takes about a minute to wake. Open the app a few minutes
  before showing it to anyone, and run a search once so the board is awake too.
- The filesystem is wiped on every sleep or redeploy, so applications and results reset.
- `DEMO_ONLY=1` turns off CV upload and locks identity fields to the synthetic student. Keep it on for any public URL.
- The mock board's forms are public. It is labelled as synthetic demo data; do not enter real details there.
