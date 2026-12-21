# Hosting JobQuest for family and friends

JobQuest can run on one always-on computer and be used by other people from any browser, on a phone or
a laptop, with nothing to install. Everyone signs in with their own account and sees only their own
resume, jobs, journal and progress. The computer that hosts it does the searching and the AI work for
everyone.

## The short answer

**Host it on the old desktop with the GTX 1660 Super, and reach it through a free tunnel.**

| | Cost |
|---|---|
| Electricity for the desktop, on 24/7 | about $6 to $10 a month |
| Tailscale Funnel (address like `https://jobquest.your-name.ts.net`) | $0 |
| *or* Cloudflare Tunnel with your own domain (like `https://jobquest.example.com`) | about $11 a year for the domain |
| Everything else (JobQuest, Ollama, the AI model) | $0 |

Why this beats the cloud, for this app:

- **The job boards.** Indeed, LinkedIn, Built In and Dice push back hard on requests from cloud
  servers (data-center addresses). From a home internet connection they behave like they do for you
  in a browser. A cloud host would lose most of the big boards.
- **The AI.** The 1660 Super runs a small model (Gemma 4 E4B, about 3 GB) entirely on its
  graphics card, quickly. No free cloud machine has a graphics card. The best free one (Oracle) runs
  the same model several times slower on its processor.
- **Privacy.** Resumes stay in your house. The free cloud AI services (Gemini's free tier, for
  instance) may keep or read what's sent to them; their own terms say not to send personal
  information.

What about the other options?

- **Amazon S3, GitHub Pages, Cloudflare Pages:** these only serve fixed files. They can't run the job
  search, the AI or the accounts, so they can't host JobQuest itself. One of them is handy for a
  public "what is JobQuest" page with a download link (see the end). S3 isn't reliably free anyway:
  new AWS accounts get credits that run out after six months.
- **The Dell R710:** skip it. It draws about 125 to 175 W at idle ($15 to $22 a month), it's loud, and its
  Xeon processors are too old for Ollama (they lack the AVX instructions Ollama needs).
- **Free cloud servers** (as of December 2026): Oracle cut its free machine to 2 cores and 12 GB in
  June 2026; Hugging Face, Koyeb and Render's free plans no longer work for an app like this; Fly.io and
  Railway give $5 a month of credit, which doesn't cover an AI. Oracle is the fallback if home hosting
  ever stops working (see "On a Linux server").

## Step by step (about an hour, once)

### 1. Get the desktop ready

1. Run Windows Update, and install the latest NVIDIA driver.
2. **Settings → System → Power & battery → Screen and sleep:** set the computer to **never** sleep. (The screen can
   still turn off.)
3. Optional but worth it: in the BIOS, set *Restore on AC power loss* to **Power On**, so it comes back
   after a power cut. Plug it into a surge protector, and use a network cable if you can.

### 2. Install Ollama and JobQuest

1. Install **Ollama** from <https://ollama.com>.
2. Install **JobQuest** (the latest `JobQuest-Setup-x.y.z.exe` from
   <https://github.com/joseph-schiro/JobQuest/releases>), open it, and set it up as usual. On the AI step,
   pick the model JobQuest recommends for that computer (for a 1660 Super it suggests Gemma 4 E4B, which runs fully on that card).
3. Set it to start with Windows: **Settings → Job search → More options → Start JobQuest when I log in**.
   Then set Windows to sign in automatically, or leave the desktop signed in.

### 2½. Bring your own JobQuest along (optional)

If you already use JobQuest on another computer and want to keep your jobs, journal and progress, move
them to the desktop before you turn on sharing. Your account on a shared JobQuest is the desktop app's own
data, so it picks everything up:

1. On the old computer, quit JobQuest (tray icon → Quit).
2. Copy the whole `%LOCALAPPDATA%\JobQuest` folder to the desktop, into the same place
   (`%LOCALAPPDATA%\JobQuest`), replacing the new, empty one. Quit JobQuest on the desktop first.
3. Open JobQuest on the desktop. Saved API keys (SerpApi, Claude) are kept by Windows, not in that folder,
   so enter them again in Settings.

Other people's existing desktop data can't be moved into their shared account yet; they start fresh.

### 3. Turn on sharing

1. In JobQuest, open **Settings → Share JobQuest with family and friends**.
2. Pick **your own** name, username and password. You'll use them to sign in from your phone or laptop.
   This account runs the place: it chooses the AI and invites everyone else.
3. Leave the web address empty for now, and click **Turn on sharing**.
4. Click **Restart now** (or quit JobQuest from the tray and open it again). It now asks everyone to sign
   in, including you; on the desktop itself, that's at <http://127.0.0.1:8765>.

### 4. Give it a web address

Pick one.

#### A. Tailscale Funnel (free)

1. Make a free account at <https://tailscale.com> (sign in with Google, Microsoft or GitHub), install
   Tailscale for Windows on the desktop, and sign in.
2. In the Tailscale admin console (<https://login.tailscale.com/admin>):
   - **Machines:** rename the desktop to `jobquest`.
   - **DNS:** turn on **MagicDNS** and **HTTPS Certificates**.
3. On the desktop, open **Terminal** (or PowerShell) and run:

   ```
   tailscale funnel --bg 8765
   ```

   If it prints a link asking you to allow Funnel, open it and allow it. `--bg` keeps it running, also
   after a restart.
4. Run `tailscale funnel status`. It shows your address, like `https://jobquest.tail1234.ts.net`.

Good to know: visitors don't need Tailscale. The address can't be changed to your own domain. Turning
on HTTPS publishes the machine and tailnet names in public certificate logs (that's how HTTPS
certificates work; it doesn't expose anything else).

#### B. Cloudflare Tunnel (your own domain, about $11 a year)

1. Make a free account at <https://dash.cloudflare.com>, and buy a domain under **Domain Registration**
   (Cloudflare charges cost price: about $11 a year for a `.com`).
2. Open **Zero Trust** (the free plan is enough) → **Networks → Tunnels → Create a tunnel** → choose
   **Cloudflared** and **Windows**.
3. It shows a command starting `cloudflared.exe service install ...`. Install cloudflared as the page
   says, then run that command in a terminal opened as administrator.
4. Under **Public hostname**, add `jobquest` . *your domain*, with service **HTTP** and URL
   `localhost:8765`.

Don't use Cloudflare's no-account "quick tunnels" (`trycloudflare.com`): they don't carry the live
updates JobQuest uses, and the address changes every time.

### 5. Finish

1. On the desktop, in **Settings → Share**, paste the address, click **Save address**, then **Restart now**.
   (This makes invite links use the right address, and lets browsers sign in through it even if the tunnel
   doesn't pass the address along.)
2. Open the new address from your phone, **with Wi-Fi turned off** (so you know it works from outside),
   and sign in with the account from step 3.
3. **Settings → Family and friends → Invite someone.** Each link works once, for one person, and
   expires in a week. **Copy a message with it** gives you a short note explaining JobQuest, with the link,
   ready to text or email. While you're there, give it a name for the sign-in page if you like
   ("The Rivera house").

## Running it

- **Invites, passwords:** *Settings → Family and friends.* If someone forgets their password, click
  **Reset password** next to their name and send them the link. **Pause** keeps someone out without
  deleting anything; **Remove** deletes their account and everything they saved (the daily backups keep a
  copy for up to a week, then it's gone from those too).
- **Updates:** update the desktop's JobQuest as usual (*Settings → Updates*). Everyone gets the new
  version the next time they load the page.
- **Backups:** JobQuest backs up everyone's data once a day by itself and keeps the last seven, as zip
  files in `%LOCALAPPDATA%\JobQuest\backups` (Settings → Family and friends shows when the last one was
  made). Those live on the same disk, so now and then copy that `backups` folder somewhere else too (an
  external drive, or an encrypted cloud folder). Everything else is in `%LOCALAPPDATA%\JobQuest` as well:
  your data, `host.db` (accounts) and `people\` (one folder per person).
- **Restoring a backup:** quit JobQuest (tray icon → Quit), move the current `%LOCALAPPDATA%\JobQuest`
  folder aside (rename it), make a new empty `JobQuest` folder, unzip the backup into it, and open JobQuest.
  Everyone is back to that day; anything newer is in the folder you moved aside.
- **If it's unreachable:** check the desktop is on and JobQuest's tray icon is there, then run
  `tailscale funnel status` (or check the tunnel in the Cloudflare dashboard).

## What people can and can't do

Everyone signed in can use the whole app with their own data: job search, matches, applications,
cover letters, the resume Forge, mock interviews with the characters, the journal. The **Tavern**
(Friends) is built in: everyone on your JobQuest can find each other, cheer each other on, and form a
party with a weekly goal, without setting up a separate realm server. Nobody from outside can join it.
Each person can hide from searches and stop sharing milestones in the Friends page.

Only you (the owner) can:

- choose the AI model and its power level, and test it,
- turn the big job boards (Indeed, LinkedIn, Dice, Built In) on or off,
- install updates, and use the computer's own features (start with Windows, desktop shortcut),
- use **Auto-apply** (it drives a browser on the host computer, which nobody else can see),
- invite, reset, pause and remove people.

Things to tell the people you invite:

- Their data is on your computer. You *could* look at it if you went digging; JobQuest doesn't show
  you anyone else's resume or jobs, but the files are on your disk. Be the kind of host you'd want.
- The AI is shared. If several people ask it for things at once, they take turns, so it can be slower.
  Background job reviews share it fairly, one at a time.
- JobQuest keeps the big boards gentle: one search at a time per board for the whole house, and if a
  board pushes back, everyone backs off for hours. A block would also hit browsing those sites from
  your home connection for a while, which is why it stays this careful.

## Safety notes

- JobQuest only listens on the computer itself (`127.0.0.1`); only the tunnel reaches it. No router
  ports are opened. Ollama stays private to the computer. Never point a tunnel at port 11434.
- Everyone has to sign in. Passwords are stored as salted scrypt hashes; sign-in cookies are HttpOnly
  and SameSite. Repeated wrong passwords are slowed down. Requests from other websites are refused.
- Links people paste (and the company websites JobQuest checks) are fetched for them, but never on your
  home network: JobQuest refuses addresses like `192.168.x.x`, `10.x.x.x` or the computer itself.
- With Cloudflare Tunnel, a single request can't take longer than about 100 seconds. JobQuest's long AI
  jobs (resume reading, cover letters) already run in the background, so this rarely matters.

## On a Linux server (the fallback)

For a machine running Linux, such as an Oracle Cloud free machine, the repository has a `Dockerfile`
and `docker-compose.yml` that run JobQuest, its own Ollama and a Cloudflare Tunnel together:

```
cp .env.example .env      # fill in the address and the tunnel token
docker compose up -d
docker compose logs jobquest | grep "setup code"       # open the address, create the owner
docker compose exec ollama ollama pull gemma4:e4b       # then choose it in Settings -> Your AI
```

Expect the AI to be slow without a graphics card, and the big job boards to block a cloud server's
address. Or skip the AI: choose *No AI for now* during setup and leave out the `ollama pull`. JobQuest
then reads resumes and judges jobs with its own rules, which a small server handles easily (an idle
Ollama with no model loaded uses little memory); cover letters and the Forge need an AI. The official job feeds (company boards, remote boards, USAJOBS, Adzuna) work fine from
anywhere. *(This setup has been written but not yet run on a real Linux server.)*

## A public page (optional)

If you'd like a page that explains JobQuest and links to your address and the Windows download, GitHub
Pages hosts one for free from this repository. The page is ready in the `docs/` folder: on GitHub, open
the repository's **Settings → Pages**, choose **Deploy from a branch**, branch `main`, folder `/docs`, and
save. It goes live at `https://joseph-schiro.github.io/JobQuest/` a minute later. To point its
"Open JobQuest" button at your address, change the one line marked in `docs/index.html`.
