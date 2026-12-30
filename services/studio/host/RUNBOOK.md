# The judges' online demo on its server: runbook

## Stop now

For the moment when something is wrong: strangers are inside, the passcode or a key has leaked, a page shows what it must not, the traffic runs away. A founder who sees it closes first and asks afterwards. Closing harms nothing: what judges wrote and approved stays. [the words after `--command`: tried; the way to the server: first time]

**1. Close.** Open https://console.cloud.google.com and choose the project `demo` at the top. Press the `>_` sign at the top right (**Cloud Shell**). A black window opens. Paste this line into it and press Enter. If Google shows a box **Authorize Cloud Shell**, press **Authorize**:

```bash
gcloud compute ssh demo-vm --project=PROJECT_ID --zone=europe-west3-a --tunnel-through-iap --quiet --command="sudo demo-watch close"
```

After a minute at most it says `CLOSED`. Open the demo on your phone: it must say "This demo is closed for now". Nobody gets in and the AI is not asked.

**Once, long before you need it (C7):** write the ID of the project (P1) in the place of `PROJECT_ID` in the two lines of this page, keep them where you find them on a bad day, and send both once. The first time Google makes a key for you in your Cloud Shell. `--quiet` keeps it from asking for a password for that key (https://docs.cloud.google.com/sdk/gcloud/reference/compute/ssh).

**The line does not work?** In the console search for **VM instances**, tick `demo-vm`, press **Stop**. Judges then see an error of their browser. **Start / Resume** at the same place starts the server again, and the demo opens with it.

**2. Make worthless what has leaked,** and make a new one. A new value goes into Secret Manager as in A6 (**Add new version**). Then at the old version: three dots > **Disable**.

| What | Where it is made worthless | The new one |
|---|---|---|
| The AI key | https://platform.claude.com/keys/api-keys > the key of the demo > **Disable**. Nobody can use it from then on | A4 |
| The passcode | here: the new one in Secret Manager, then step 3. Every judge has to sign in again | A8; tell it to the judges |
| The address of the messages | https://api.slack.com/apps > the app > **Incoming Webhooks** > remove the address | A5 |
| Somebody was on the server or in the program | all three above, and `DEMO_SECRET` with its line in B5. It ends every session and approval. And the line of step 1 once more, with `sudo systemctl disable demo` between the quotation marks, so that a restart at night does not start the program again behind the closed door | open only when it is clear what happened. First the same line with `sudo systemctl enable demo` |

**3. Open again,** on Eldon's word. The same black window:

```bash
gcloud compute ssh demo-vm --project=PROJECT_ID --zone=europe-west3-a --tunnel-through-iap --quiet --command="sudo demo-watch open"
```

It takes up to three minutes, starts the demo with the newest values of Secret Manager and ends with `OPEN`. When it says `STILL CLOSED`, the demo does not start: part D, "The demo is down". With the old passcode judges go on where they were.

**Good to know.** It stays closed until somebody opens it, also after a restart of the server. While the demo is stopped it deletes nothing. If it stays closed for days, start it behind the closed door, on the server: `sudo systemctl start demo`. Nobody gets in, and words that are 30 days old are deleted. Is it only one visitor who does harm? Part D, "One visitor".

---

## What this is

Plan row WEB-062, [ADR-0141](../../../docs/decisions/ADR-0141-online-judge-demo.md) (item 10: one small container in Frankfurt). Internal. The host is Google Cloud in Frankfurt (Eldon, 2026-12-25). What the service itself needs stands in [the README of the studio](../README.md), "Online judge demo".

**Do not start before** there is one named commit. The demo is installed from one commit of the demo branch `web-062-online-service` and from nothing else ([ADR-0176](../../../docs/decisions/ADR-0176-the-judges-demo-starts-from-one-named-commit.md), accepted by both founders on 2026-12-26):
1. **#1087 is merged into the demo branch first.** Without that merge the branch does not hold this folder, so B6 stops and B7 has nothing to copy.
2. **Then the commit is named** on #950, with all 40 characters. A commit from before that merge does not work.
3. **Both sides have read exactly that commit** for security, and no Blocker or High is open. Until then nothing of it goes on the server.
4. **The whole try is green at exactly that commit:** a run of `try_on_linux.sh` on GitHub, before and after the restart of its machine, that says `ALL PASSED` both times. The link to the run stands on #950 beside the commit. How it is started: part D, "Before a changed file".

**Judges come only after** the partner's side has read all 17 parts of the demo with no Blocker or High open, the cap on the traffic is tested (C7), and Eldon has said the word on the day (ADR-0141). Until then the server is for our own tests.

**What is tried and what is not.** [`try_on_linux.sh`](try_on_linux.sh) runs the files of this folder on a real Debian 13 machine on GitHub: marked **[tried]** here. Every command that needs Google runs for the first time when you do it: marked **[first time]**. The last part says what only the real server can show. Web pages named here were read on 2026-12-25.

One server, one disk for the data at `/data`, our container, and nginx in front of it. No secret stands in this file, in the repo or on the disk that is backed up.

| File here | What it is |
|---|---|
| `install.sh` | puts everything below in its place; safe to run again |
| `nginx.conf` | the front door: https, whole requests, limits, no list of visitors; and the container's way out |
| `demo-firewall` | lets the container out to two names and nowhere else; caps connections, one visitor's traffic of a day and all traffic of a month |
| `demo-prepare`, `demo.service` | before each start the disk, the firewall and the settings; then one container without any rights |
| `demo-watch` | every minute: messages to the founders' channel (A5); closes the site when the month's traffic is used up; closes and opens it by hand. When it goes wrong itself, `demo-watch-failed.service` says so |
| `journald.conf`, `apt.conf`, `apt-timer.conf`, `nginx-restart.conf` | logs for 14 days, updates at night, nginx comes back when it dies and starts only while the traffic is counted |
| `end.sh` | part E, in Cloud Shell: deletes the server, the backups and the rest, in the demo's own project only |
| `check_front.py`, `check_way_out.py` | check the front door from outside, and from inside the container what it can reach |

---

## A. What people do by hand

**Nothing is created, the project included, before the partner has agreed the price.** What was agreed stands in #950 (2026-12-25: up to 60 USD a month). The demo gets a project of its own in the company's account at Google Cloud, which is on the partner's side. The partner does P1 to P5 once. Eldon does A1 to A9; the text says when it is Eldon's turn. Part B runs with Eldon's sign-in.

**Never into a chat, a mail, a screenshot or the vault:** the passcode, the AI key, the alert address, a Google password, sign-in codes, card numbers. **Fine to share:** the project ID, the demo's address on the internet, the server's IP number, everything part B prints.

### The partner, once

These steps need rights on the company's account that an owner of one project does not have.

**P1. The project.** https://console.cloud.google.com > the project name at the top > **New project**. Name: `demo`, billing account: the company's. This needs the right to make projects and, on the billing account, **Billing Account Administrator**, or **Billing Account User** and **Viewer** together (https://docs.cloud.google.com/billing/docs/how-to/modify-project). Tell Eldon the **Project ID** (it stands under the name).

**P2. The free trial.** While the account is on the trial, Google stops the server when the 90 days or the credit are over, and deletes it 30 days later. If that day is before the end of the event: **Billing** > **Activate** (upgrade); what is left of the credit stays usable (https://docs.cloud.google.com/free/docs/free-cloud-features). Only a Billing Account Administrator can. An account on the trial cannot ask for higher quotas either (same page). So look at two numbers as soon as the project exists, in **IAM & Admin** > **Quotas & System Limits**, for `europe-west3`: C4D processors and Hyperdisk Balanced. If one of them is too low for the faster machine (part D, last point), the upgrade has to come before that machine.

**P3. The budget.** **Billing** > **Budgets & alerts** > **Create budget** > **Alerts only**, for this project alone, with the agreed price of a month. Keep 50, 90 and 100 percent, and tick **Email alerts to project owners** too, so that Eldon hears of it. It writes mails; it does not stop the spending. What does stands in part D, "What limits the cost". Whoever has **Billing Account Administrator** or **Billing Account Costs Manager** on the billing account can make it, and can tick **Read-only for project users**, so that nobody in the project changes it. An owner of the project can make one too, for this one project (https://docs.cloud.google.com/billing/docs/how-to/budgets, "Project-scoped billing permissions"; the right is `billing.resourcebudgets.write`, https://docs.cloud.google.com/iam/docs/roles-permissions/billing).

**P4. Eldon as owner of this project only.** In the project: **IAM & Admin** > **IAM** > **Grant access** > Eldon's Google address > role **Owner**. It has to be done in the console, not by a command (https://docs.cloud.google.com/iam/docs/granting-changing-revoking-access). If the company's account has an organisation and Eldon's address is from outside it, two more things, both for an administrator of the organisation:
- Google may refuse the address: organisations made since May 2024 admit only their own domain (https://docs.cloud.google.com/resource-manager/docs/secure-by-default-organizations). An exception for this project solves it.
- To reach the server, Eldon needs the role **Compute OS Login External User**, which is given on the organisation (https://docs.cloud.google.com/compute/docs/oslogin/set-up-oslogin).

A Google address inside the company's domain for Eldon makes both unnecessary.

**P5. Who may look.** Every **Owner** can read the secrets, also those who have the role from above, from the organisation or a folder; **IAM** shows them too. Leave only the people whom both founders want there. Look for more roles: **Compute Admin**, **Compute Editor**, **Compute Instance Admin** (both of them) and **Compute OS Admin Login** let somebody sign in to the server as administrator (`compute.instances.osAdminLogin`, https://docs.cloud.google.com/iam/docs/roles-permissions/compute). Together with the right to use Google's tunnel and to act as the server's account (https://docs.cloud.google.com/compute/docs/oslogin/set-up-oslogin), such a person reads the secrets there. Google's page names several more roles with that right.

Whoever runs the server without being Owner needs three roles in this project: **Compute OS Admin Login**, **IAP-secured Tunnel User**, and **Service Account User** on `demo-vm`. An Owner has all of it (https://docs.cloud.google.com/iam/docs/roles-permissions/compute, https://docs.cloud.google.com/iam/docs/roles-permissions/iap).

### Eldon

Use the Mac's own Terminal app when a step says Terminal, not the terminal panel beside a Claude chat: Claude can read that panel. Do not sign in to Google Cloud with a tool on your Mac: whoever works there, an AI agent too, could then read the secrets. Part B runs in the browser instead.

**A1. Your sign-in.** Open https://myaccount.google.com/security and turn on 2-Step Verification. Then https://console.cloud.google.com, sign in, read and accept Google's terms yourself, and choose the project `demo` at the top. You open no account of your own and type no card.

**A2. Lower the quotas.** Right after P2, because an account on the trial can't change them here. P2 comes shortly before the trial ends, so part B does not wait for this step. They are Google's own upper limits for the project, so a mistake can't start more or bigger machines. An owner can raise them again, so they don't stop somebody who has an owner's sign-in. **IAM & Admin** > **Quotas & System Limits**: find the name with **Filter**, tick its box, **Edit**, type the lower number, **Done**, **Submit request** (https://docs.cloud.google.com/docs/quotas/view-manage). **[first time]**: which of them Google lets you lower shows on the page; leave out the others and say which.

| Quota | New value |
|---|---|
| CPUs (all regions) | 2 |
| VM instances, region `europe-west3` | 1 |
| GPUs (all regions) | 0 |
| In-use external IP addresses, region `europe-west3` | 1 |
| Persistent disk SSD (GB), region `europe-west3`; with the faster machine the one for Hyperdisk Balanced too | 50 |
| Snapshots | 10 |

*Now part B, steps B1 to B5. B3 prints the server's IP number.*

**A3. The address.** Where your domain is managed, add a record: type `A`, name = `demo`, because the address is `demo.seshna.com`, value = the IP number from B3. Add no `AAAA` record. At Cloudflare: **Proxy status: DNS only** (grey cloud). Behind Cloudflare's proxy nginx and the firewall would count Cloudflare's addresses instead of the visitors', and Cloudflare could read the passcode. To see that it is right, in Terminal: `dig +short demo.seshna.com A` shows the IP number from B3 and nothing else. The address becomes public knowledge as soon as the certificate is made (B8), because certificates are listed publicly. The passcode is what keeps strangers out.

**A4. The AI key.** Open https://platform.claude.com/settings/workspaces > **Create workspace**, name `Seshna demo`. Then https://platform.claude.com/spending/spend-limits > under **Workspace limits** choose it > **Set limit** > 50 USD a month. Then https://platform.claude.com/keys/api-keys > **Create key**:
- **Scope:** this one workspace. A key for the whole organisation does not work here.
- **Expiration:** 7 June 2027, about a week after the end day. A preset of 30 days could switch the AI off in the middle of the event, and it cannot be changed later (https://platform.claude.com/docs/en/manage-claude/api-keys).
- Keep the page open until A6, then close it.

**A5. The alert.** The alarms go to a Slack channel that both founders read (Eldon's answer in chat, 2026-12-25). Make the channel, both of you in it, with notifications on the phone. Then its address: https://api.slack.com/apps > **Create New App** > **Incoming Webhooks** > switch on > **Add New Webhook to Workspace** > choose that channel > copy the address. It is a secret (https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks).

**A6. Put in the two secrets.** In the Google console, search for **Secret Manager**. Four names are there, made by B5. For `ANTHROPIC_API_KEY`: three dots at the right > **Add new version** > paste the key > **Add new version**. The same for `DEMO_ALERT_URL` with the address from A5. Leave the other two: B5 has filled them, `DEMO_PASSCODE` with one for testing only.

*Now steps B6 to B9, then part C. C4 needs you for a few minutes.*

**A7. The mail when the demo is down.** Before C9. Google console > search **Uptime checks** > **Create uptime check**. Protocol HTTPS, resource type URL, hostname = the demo's address without `https://`, path `/healthz`, every 5 minutes. **Continue**: content matching on, contains `{"ok": true}`, with both brackets: while the AI is only the stand-in of C4, the page says more than that, so the mail also comes when it was left on. **Continue**: name it, choose your e-mail under **Notification channels** (add it there the first time). **Test**, then **Create**. Make a second one for the path `/demo/` without content matching (https://docs.cloud.google.com/monitoring/uptime-checks).

**A8. The real passcode, last.** After C1 to C9 have passed, open Terminal on your Mac and paste:

```bash
python3 -c 'import secrets; w=[x.strip() for x in open("/usr/share/dict/words") if x.strip().isascii() and x.strip().isalpha() and x.strip().islower() and 5<=len(x.strip())<=7]; print("-".join(secrets.choice(w) for _ in range(4)))'
```

It prints four words with dashes. Run it again until you like the words. Save them in your password manager. Put them into `DEMO_PASSCODE` as in A6. Then ask for step C10. About one in 300 is refused by the service as too easy to guess; the log says so, and you make another.

**A9. The word.** Only after every line of part C has its tick, and the partner's side has read all 17 parts with no Blocker or High open, open `https://` + the demo's address + `/healthz`. It must show `{"ok": true}` and nothing else. Then say in the chat that the demo may open.

---

## B. Setting it up

B1 to B6 run in the browser: Google console > the `>_` sign at the top right (**Cloud Shell**). Paste one block at a time and read what it says. No block shows a secret. Replace the words in CAPITALS in B1.

**B1. Names [first time]**

```bash
cat > ~/demo.env <<'END'
PROJECT=PROJECT_ID
HOST=DEMO_HOSTNAME
COMMIT=FULL_NAMED_COMMIT
MACHINE=t2d-standard-1
DISK=pd-balanced
# MACHINE=c4d-standard-2
# DISK=hyperdisk-balanced
# SPEED="--provisioned-iops=3000 --provisioned-throughput=140"
# BOOT_SPEED="--boot-disk-provisioned-iops=3000 --boot-disk-provisioned-throughput=140"
REGION=europe-west3
ZONE=europe-west3-a
VM_SA=demo-vm@$PROJECT.iam.gserviceaccount.com
BUILD_SA=demo-build@$PROJECT.iam.gserviceaccount.com
REPO=$REGION-docker.pkg.dev/$PROJECT/demo
export CLOUDSDK_CORE_PROJECT="${PROJECT:?}"
END
. ~/demo.env && gcloud projects describe "$PROJECT" --format='value(name,projectId)'
```

It must print `demo` and the ID of P1. The last line of the file makes this project the one that every `gcloud` in this window works in, whatever is chosen at the top (https://docs.cloud.google.com/sdk/docs/properties). **In every new window of Cloud Shell, first `. ~/demo.env`.** The four lines with `#` are the faster machine, should C4 ask for it: take the `#` away. Its last two keep the disks at the speed that is in their price. The heavy work runs in one process on one core, so more cores of the same kind do not help. What either costs a month stands in the price sheet that the partner agrees to.

**The rights for all of part B:** Owner of the project is enough. If Google answers with the word `constraint`, the organisation has a rule of its own: send that line to the partner.

**B2. Services, two helpers with few rights, the image store [first time]**

```bash
gcloud services enable compute.googleapis.com iap.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com monitoring.googleapis.com \
  iam.googleapis.com cloudresourcemanager.googleapis.com
gcloud iam service-accounts create demo-vm
gcloud iam service-accounts create demo-build
gcloud artifacts repositories create demo --repository-format=docker --location="$REGION"
gcloud artifacts repositories add-iam-policy-binding demo --location="$REGION" \
  --member="serviceAccount:$VM_SA" --role=roles/artifactregistry.reader
gcloud artifacts repositories add-iam-policy-binding demo --location="$REGION" \
  --member="serviceAccount:$BUILD_SA" --role=roles/artifactregistry.writer
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$BUILD_SA" \
  --role=roles/logging.logWriter --condition=None
gcloud storage buckets create "gs://$PROJECT-demo-src" --location="$REGION" --uniform-bucket-level-access
gcloud storage buckets add-iam-policy-binding "gs://$PROJECT-demo-src" \
  --member="serviceAccount:$BUILD_SA" --role=roles/storage.objectViewer
# Google's ready-made helper may have the wide role Editor. Nothing here uses it.
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
gcloud iam service-accounts disable "$NUMBER-compute@developer.gserviceaccount.com"
```

If a command says that a helper does not exist, wait a minute and send it again. The server's helper `demo-vm` may read this one image store and the four secrets, nothing else.

**B3. Network, firewall, address [first time]**

```bash
gcloud compute networks create demo-net --subnet-mode=custom
gcloud compute networks subnets create demo-sub --network=demo-net --region="$REGION" \
  --range=10.10.0.0/24 --stack-type=IPV4_ONLY
gcloud compute firewall-rules create demo-web --network=demo-net --allow=tcp:80,tcp:443 \
  --source-ranges=0.0.0.0/0 --target-tags=demo
gcloud compute firewall-rules create demo-ssh --network=demo-net --allow=tcp:22 \
  --source-ranges=35.235.240.0/20 --target-tags=demo
gcloud compute addresses create demo-ip --region="$REGION" --network-tier=STANDARD
gcloud compute addresses describe demo-ip --region="$REGION" --format='value(address)'
```

The last line prints the IP number for A3. **Standard tier** on the address and on the server: there the first 200 GiB a month to the internet are free for the whole billing account (https://cloud.google.com/vpc/network-pricing), and the server's own cap stays below that. The tier of an address can't be changed later (https://docs.cloud.google.com/network-tiers/docs/overview). Port 22 is open only to Google's own tunnel, which asks for a Google sign-in. Flow logs and firewall logs, which would record visitors' addresses, stay off: switch neither on. The server gets no IPv6 address, so there is no second firewall to forget.

**B4. Backups, disk, server [first time]**

```bash
gcloud compute resource-policies create snapshot-schedule demo-daily --region="$REGION" \
  --daily-schedule --start-time=21:00 --max-retention-days=3 \
  --on-source-disk-delete=apply-retention-policy --storage-location="$REGION"
gcloud compute disks create demo-data --zone="$ZONE" --size=10GB --type="$DISK" $SPEED --resource-policies=demo-daily
gcloud compute instances create demo-vm --zone="$ZONE" --machine-type="$MACHINE" \
  --image-family=debian-13 --image-project=debian-cloud --boot-disk-size=20GB --boot-disk-type="$DISK" $BOOT_SPEED \
  --disk=name=demo-data,device-name=demo-data,auto-delete=no \
  --subnet=demo-sub --address=demo-ip --network-tier=STANDARD --tags=demo \
  --service-account="$VM_SA" --scopes=cloud-platform \
  --metadata=enable-oslogin=TRUE,block-project-ssh-keys=TRUE,serial-port-enable=FALSE \
  --shielded-secure-boot --deletion-protection
```

A minute later, the way to the server, once and without a question. It makes your key for the server, without a password, in your own Cloud Shell. Without this line the question for that password would swallow the next line you paste:

```bash
gcloud compute ssh demo-vm --zone="$ZONE" --tunnel-through-iap --quiet --command=true && echo "the way to the server is open"
```

**Why backups for 3 days and not 7:** Google keeps a deleted snapshot 3 more days in a recycle bin, also one that its schedule deleted (https://docs.cloud.google.com/compute/docs/disks/retain-deleted-resources). 3 + 3 = 6, and a day in which the schedule may be late: inside the 7 days that the sign-in page promises.

**B5. The four secrets [first time]**

```bash
for N in DEMO_PASSCODE DEMO_SECRET ANTHROPIC_API_KEY DEMO_ALERT_URL; do
  gcloud secrets create "$N" --replication-policy=user-managed --locations="$REGION"
  gcloud secrets add-iam-policy-binding "$N" --member="serviceAccount:$VM_SA" --role=roles/secretmanager.secretAccessor
done
openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add DEMO_SECRET --data-file=-
openssl rand -hex 16 | tr -d '\n' | gcloud secrets versions add DEMO_PASSCODE --data-file=-
```

Neither value is shown or lands in the list of past commands. The passcode is one for testing. *Now A3 to A6.*

**B6. The image, from reviewed code [the package, and the image on Debian: tried; the build at Google: first time]**

On the Mac, from the repo, by whoever coordinates. This makes a package of exactly the committed files; no secret is in it, and no Docker runs:

```bash
COMMIT=FULL_NAMED_COMMIT
rm -f ~/Desktop/demo-src.tgz
git fetch origin web-062-online-service &&
  [ "$(git rev-parse FETCH_HEAD)" = "$COMMIT" ] &&
  git cat-file -e "$COMMIT:services/studio/host/install.sh" &&
  git archive --format=tar.gz -o ~/Desktop/demo-src.tgz "$COMMIT" contracts services components/compliance docs/brand web &&
  shasum -a 256 ~/Desktop/demo-src.tgz &&
  echo "PACKED: the named commit" || echo "STOP: no package was made"
```

`COMMIT` is the commit named on #950, copied from there and not from the branch. It must end with `PACKED`. `STOP` means that the newest commit of the demo branch is another one than the named one, or that #1087 is not merged into it yet. Then nobody has read what would be installed: both sides read the new commit and name it, and only then B6 goes on. So nothing is merged into the demo branch between the naming and the package. Keep the package on the Mac until part E is done.

In Cloud Shell: three dots > **Upload** > `demo-src.tgz`. Then:

```bash
. ~/demo.env
sha256sum ~/demo-src.tgz   # the same long number as on the Mac
IMAGE="$REPO/judges:$COMMIT"
cat > ~/build.yaml <<END
steps:
- name: gcr.io/cloud-builders/docker@sha256:0141d23845dcca94e67dad1edc3dab4feed7f880e55d10e5acf93545c5889fb0
  args: ['buildx', 'version']
- name: gcr.io/cloud-builders/docker@sha256:0141d23845dcca94e67dad1edc3dab4feed7f880e55d10e5acf93545c5889fb0
  env: ['DOCKER_BUILDKIT=1']
  args: ['buildx', 'build', '--load', '-f', 'services/studio/Dockerfile', '-t', '$IMAGE', '.']
images: ['$IMAGE']
serviceAccount: 'projects/$PROJECT/serviceAccounts/$BUILD_SA'
options:
  logging: CLOUD_LOGGING_ONLY
timeout: 1800s
END
gcloud builds submit ~/demo-src.tgz --config="$HOME/build.yaml" --region="$REGION" \
  --gcs-source-staging-dir="gs://$PROJECT-demo-src/source"
gcloud artifacts docker images describe "$IMAGE" --format='value(image_summary.fully_qualified_digest)'
```

`buildx` has to stand in `args`. The plain `build` of Google's builder (Docker 20.10.24) reads the order of the lines in `Dockerfile.dockerignore` differently and sends test files along, so the check in the Dockerfile stops it with "Build with BuildKit"; that happened at Google on 2026-12-26. The partner's side then tried `buildx build --load` of the same builder image on a Docker 20.10.24 of its own, as far as that check: it passes, with the right files ([#1087](https://github.com/EldonsLogic/Orrery/pull/1087#issuecomment-8092755055)). **A whole build with `buildx` at Google is not proved yet.** When it fails, stop here: nothing has reached the server.

**The builder is pinned,** because it makes the image that gets the AI key. The fingerprint is the one that Google's registry gave for `latest` on 2026-12-26, without a sign-in. By its own description it holds Docker 20.10.24 and was made on 2026-12-24. The first step of the build prints the version of `buildx`: it must say `v0.23.0`, the one that the partner's side tried. Another version: stop, do not take this image to the server, and tell both sides.

A new pin is needed when Google no longer has this image (the build says that it is not found), and it is worth a look with each new version of the demo. This line in Cloud Shell shows the fingerprint of today:

```bash
curl -fsSI -H 'Accept: application/vnd.docker.distribution.manifest.v2+json' https://gcr.io/v2/cloud-builders/docker/manifests/latest | grep -i '^docker-content-digest'
```

Put it into both `name` lines above, with the version that its `buildx` prints. That changes this folder, so it comes as every other change: both sides read it, and a new commit is named.

The last line prints the image with `@sha256:` and its fingerprint. That goes to the server: a name can be pointed at something else later, a fingerprint cannot, and `install.sh` takes nothing else. If Google refuses to build in Frankfurt for a new project, use `--region=europe-west1`: the build holds only our code, nothing of a judge.

**B7. Set up the server [install.sh: tried; the way there: first time]**

In Cloud Shell. The files come out of the package that was just checked:

```bash
mkdir -p ~/demo-src && tar -xzf ~/demo-src.tgz -C ~/demo-src services/studio/host
gcloud compute scp --recurse --zone="$ZONE" --tunnel-through-iap --quiet ~/demo-src/services/studio/host demo-vm:~/
gcloud compute ssh demo-vm --zone="$ZONE" --tunnel-through-iap --quiet
```

On the server:

```bash
sudo sh host/install.sh DEMO_HOSTNAME 2027-06-01 IMAGE_WITH_SHA256_FROM_B6
```

The day is the first one on which the demo is closed (UTC): 1 June 2027, so the demo stays open until the end of May (#950, 2026-12-27). It takes a few minutes and must end with `NEXT: the certificate`. `STOP:` says what is wrong, and nothing was started. It formats the data disk only when nothing at all is found on it.

**B8. The certificate and the front door [the front door: tried; the certificate: first time]**

Needs the record of A3. Until here the server answers nobody, except Let's Encrypt who look at it for the certificate. The first line says yes to the terms of Let's Encrypt, who make the certificate, and names hello@seshna.com as the contact. Eldon accepted both in chat on 2026-12-25, for `demo.seshna.com` and no other address.

```bash
sudo certbot certonly --webroot -w /var/www/html -d DEMO_HOSTNAME --agree-tos -m hello@seshna.com --no-eff-email --deploy-hook "systemctl reload nginx"
sudo sh host/install.sh DEMO_HOSTNAME 2027-06-01 IMAGE_WITH_SHA256_FROM_B6
sudo certbot renew --dry-run
```

The second line is the one of B7 again. Now it must end with `DONE`. The third shows that the certificate can renew itself.

**B9. Start [tried]**

```bash
sudo systemctl restart demo
sudo journalctl -u demo -f -o cat
```

Wait up to two minutes for the line with `"event": "started"`, then press Ctrl and C.

---

## C. Proof, before anybody gets the address

Every line needs its tick. On the server after `sudo -i`, unless it says otherwise. **Never run `docker inspect demo` without `--format`, and never show `/run/demo/env`: both print the secrets.**

**C1. The start.** `journalctl -u demo -o cat | grep -E '"(rehearsed|started)"' | tail -2`
Must show `"ok": true`, `"ai": true`, `"ai_stand_in": false`, `"alert": true`, `"ip_header": "X-Forwarded-For"` and `"end_day": "2027-06-01"`.

**C2. The right image, without root, on the lasting disk.**

```bash
docker inspect demo --format '{{.Config.Image}} read-only {{.HostConfig.ReadonlyRootfs}}'
docker exec demo id -u                 # 10001
findmnt /data && ls -ln /data          # its own disk; demo.sqlite belongs to 10001, -rw-------
```

**C3. The doors inside are closed.** Before `sudo -i`, in the folder where `host` lies. It must end with `PASS`:

```bash
sudo docker exec -i demo python - < host/check_way_out.py
```

It asks from inside the container: the AI and the host of the messages answer; Google's address for the server's rights, the rest of the internet and the server's own ways in do not. The front door must not reach Google's address either, this must say "refused" at once:

```bash
sudo runuser -u www-data -- curl -sS -m 5 -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/
```

That address also looks up names, on port 53, and there the front door may ask. The first line must fail or print another number than 200: no rights are given away on that port. The second must print `names: True`:

```bash
sudo runuser -u www-data -- curl -sS -m 5 -o /dev/null -w '%{http_code}\n' -H 'Metadata-Flavor: Google' http://169.254.169.254:53/computeMetadata/v1/
sudo runuser -u www-data -- python3 -c 'import socket; s = socket.create_connection(("169.254.169.254", 53), 5); q = b"\0\7\1\0\0\1\0\0\0\0\0\0\3api\11anthropic\3com\0\0\1\0\1"; s.sendall(len(q).to_bytes(2, "big") + q); print("names:", s.recv(512)[2:4] == b"\0\7")'
```

If the first one prints 200, do not open: whoever takes over the front door could then fetch the server's rights.

The container's way to the AI goes through the same nginx and its same 8,000 places. When all of them are taken, nginx first ends connections on which nothing happens; if that is not enough, a new call to the AI fails, as when the AI cannot be reached, and the calls under way go on (from reading, not tried).

Then `sudo systemctl restart docker`, wait two minutes, and the first two checks again. After the restart of the whole server (C8), both once more.

**C4. Ten judges at once, three times in a row, without cost. Only this, on the real server, decides whether the machine is fast enough.** On the server:

```bash
. /etc/demo/image
docker run -d --rm --name stand-in --network demo-net --read-only --cap-drop ALL "$IMAGE" \
  python -m services.studio.stand_in_ai --host 0.0.0.0 --port 9000
touch /run/demo/load-run && systemctl restart demo
sleep 60; journalctl -u demo -o cat | grep '"started"' | tail -1    # "ai_stand_in": true
```

Eldon, in Terminal on the Mac. The test passcode is in Secret Manager: `DEMO_PASSCODE` > three dots at the version > **View secret value** > copy. The check asks for it; paste it there, it is not shown:

```bash
cd FOLDER_OF_THE_REPO
python3 services/studio/load_check.py https://DEMO_HOSTNAME
```

Where nobody can type, add `--passcode-file FILE`: a file with the passcode that only you can open (`chmod 600 FILE`), deleted right afterwards.

Run it **three times, one right after the other**. The machine is fast enough when all three end with `PASS` and leave room: the worst **company, first look** is 15 seconds or less and the worst **approve the plan** 7 or less. The page itself gives up after 30 and 20. One network may do three such runs a day, because an address may open 40 spaces.

**When one of the three fails or leaves less room, no judge gets the address.** The way out is the faster machine (part D, last point). It costs more than the partner was asked for, so Eldon asks the partner again first. Then all three runs once more, on the new machine.

What is known before, read 2026-12-25: `t2d-standard-1` is one whole core of an AMD EPYC 7B13, 2.45 GHz and 3.5 at most (https://docs.cloud.google.com/compute/docs/cpu-platforms, https://docs.cloud.google.com/compute/docs/general-purpose-machines). AMD gives the same generation and the same two numbers for the EPYC 7763 (https://www.amd.com/en/products/processors/server/epyc/7003-series/amd-epyc-7763.html). So the nearest thing to it at GitHub is a test machine with that processor. There, on 2026-12-25, with ten judges at once through this front door, its limits and its firewall:

| Code, and what the server had of the EPYC 7763 | First look at the company, worst (20 allowed, C4 wants 15) | Approve the plan, worst (10 allowed, C4 wants 7) | Judges at the end |
|---|---|---|---|
| without #1093, 4 cores, two runs | 31.2 and 31.5 s | 13.8 and 14.0 s | 0 of 10 |
| with #1093, 4 cores, 42 runs on seven machines | 11.8 to 17.4 s | 3.4 to 6.4 s | 10 of 10 each time |
| with #1093, one core, 42 runs on the same seven | 9.6 to 14.4 s | 2.8 to 4.9 s | 10 of 10 each time |

#1093 is the change that makes ten judges at once possible. **Without it no judge gets the address.** With it `t2d-standard-1` looks fast enough, with little room: 0.6 seconds in the slowest run on one core. With one core for the server, the judges' own work was done by three other cores, as it will be on the judges' computers. With 4 cores both shared them, and 14 of those 42 runs took longer than the 15 seconds that C4 wants. Half of the runs came from one address, half from ten. The test machine is a virtual one inside another, and its kernel could use the other cores too, so these numbers do not replace the three runs above. The speed of one core decides: on an older processor at the partner's side ten judges with #1093 took 37 to 39 seconds and 29 to 32 for the approval, both over the limits (#950). Runs: https://github.com/EldonsLogic/Orrery/actions/runs/51809959676, https://github.com/EldonsLogic/Orrery/actions/runs/51813538064, https://github.com/EldonsLogic/Orrery/actions/runs/51815696598 and https://github.com/EldonsLogic/Orrery/actions/runs/51819620783.

`c4d-standard-2` is one core with two threads of an EPYC 9B45, two generations newer, 2.7 GHz and 4.1 at most. How much faster our service runs on it is UNVERIFIED; Google publishes no comparable measurement of either. The nearest we have: on an EPYC 9V45 at GitHub, by its name of the same generation as the 9B45, the first look took 10.9 seconds at worst, on 4 cores.

`does not say that its AI is the stand-in`: nothing was sent and nothing was paid; do the lines on the server above once more. An hour after its start the demo stops asking the stand-in by itself and says so in the channel; `systemctl restart demo` gives another hour. The mail of A7, if it is set up already, comes during the load run, and that is right. Then on the server, always:

```bash
rm -f /run/demo/load-run; docker stop stand-in; systemctl restart demo
sleep 60; journalctl -u demo -o cat | grep '"started"' | tail -1    # "ai_stand_in": false
```

**C5. Slow visitors, invented addresses, two networks.** On the Mac, from the repo:

```bash
python3 services/studio/check_proxy.py https://DEMO_HOSTNAME --ip-header X-Forwarded-For
```

After about two minutes it asks for a second network: switch the phone's Wi-Fi off, share its connection with the Mac (Personal Hotspot), press Enter. Then it asks for the first network again. It must end with `PASS`. `FAIL` with "one address for both" means that all judges would share one limit: do not open. "can't tell": run it again.

The line about 160 unfinished bodies shows less here than elsewhere: our front door lets 40 of them wait for one address and refuses the other 120 at once. The limit itself is counted in C6, and the try holds all 3,000 places from 77 addresses. **[tried]**

**C6. The rest of the front door.** On the Mac. It must end with `PASS`:

```bash
python3 services/studio/host/check_front.py https://DEMO_HOSTNAME   # names, https, size, the share of one address
```

Before the wrong passcodes and the crowd of requests it looks whether our demo is at this address. `STOP` means that it did not see it there: look at the address, and whether the demo is open, then run it again. At the end it sends 2,600 requests within a few seconds and then waits 21 seconds, until this address is served again.

Then in Cloud Shell. Both must fail:

```bash
. ~/demo.env; IP=$(gcloud compute addresses describe demo-ip --region="$REGION" --format='value(address)')
curl -m 5 "http://$IP:8080/healthz"; nc -zvw 5 "$IP" 22
```

On the server. It must print nothing: the server has no IPv6 address. The share of one address counts IPv4 only:

```bash
ip -6 addr show scope global
```

The checks of C5 and C6 type wrong passcodes on purpose. For 15 minutes afterwards the demo takes only the right passcode from your network and answers a mistyped one with "wait". That is why C4 comes first. On the server, `systemctl restart demo` clears the count.

**C7. The messages, "Stop now", and the cap on traffic.** The channel of A5 shows two test messages to both founders, one from the server and one from inside the demo:

```bash
demo-watch test
docker exec demo python -c "import os; from services.studio.notify import webhook; webhook(os.environ['DEMO_ALERT_URL'])('a test from inside the demo')"
```

Then a third one, that the watch does not work as it should. The first command puts a folder in the place where the watch writes its count, and the second lets it look, so an error in this window is right; the third takes the folder away. The rules of the firewall are not touched:

```bash
mkdir /var/lib/demo/sent.new; systemctl start demo-watch; rmdir /var/lib/demo/sent.new
```

Then steps 1 and 3 of "Stop now", exactly as they stand there, by everybody who may have to close the demo one day, each with their own sign-in. Then let the server believe that the month is nearly used up:

```bash
echo "$(TZ=UTC+9 date +%Y-%m) 204500000000" > /var/lib/demo/sent && demo-firewall replace
```

`demo-firewall replace` puts new rules in the place of the old ones in one step. There is no moment without them, and when the new ones cannot be loaded, it ends with an error and the old ones go on. The count of the month goes on from the disk. The 400 MB of the day start again for every address (part D, "One visitor").

Within about a minute the page says that the demo is closed, and the channel shows a message. `demo-watch open`: the page is back.

**C8. It comes back by itself.** Sign in, send one message (this one uses the real AI), approve the plan. Then `reboot`. After three minutes: the page opens, you are still signed in, the plan is still approved, and `started` says `"spaces": 1` or more. Repeat C3, and look at `cat /var/lib/demo/sent`: the number went on.

**C9. Backups, the mail, the logs.**

```bash
# in Cloud Shell: a backup by hand, and where it lies
gcloud compute snapshots create demo-drill --source-disk=demo-data --source-disk-zone="$ZONE" --storage-location="$REGION"
gcloud compute snapshots list --format='table(name,storageLocations,creationTimestamp)'
gcloud compute disks create demo-drill --source-snapshot=demo-drill --zone="$ZONE" --type="$DISK"
gcloud compute instances attach-disk demo-vm --disk=demo-drill --device-name=demo-drill --zone="$ZONE"
```

```bash
# on the server: does the copy open? It must print: ok
mkdir -p /run/drill && mount -o nodev,nosuid,noexec /dev/disk/by-id/google-demo-drill /run/drill
D=$(mktemp -d) && cp /run/drill/demo.sqlite* "$D"/ && python3 -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0])' "$D/demo.sqlite"
rm -rf "$D"; umount /run/drill
journalctl -b | grep -E '([0-9]{1,3}\.){3}[0-9]{1,3}' | grep -vE '169\.254|10\.10\.|172\.(17|30)\.|127\.0\.0|0\.0\.0\.0|35\.235\.24' | head
```

The last line must show no visitor's address (yours is easy to look for). Then in Cloud Shell remove the drill. Its copy stays in the recycle bin for up to 3 days; it holds test data only:

```bash
gcloud compute instances detach-disk demo-vm --disk=demo-drill --zone="$ZONE"
gcloud compute disks delete demo-drill --project="${PROJECT:?}" --zone="$ZONE" --quiet
gcloud compute snapshots delete demo-drill --project="${PROJECT:?}" --quiet
gcloud beta compute recoverable-snapshots list --project="${PROJECT:?}" --format='yaml(name,originalResource.creationTimestamp,purgeTimestamp)'
```

Look at the last answer: from the first time (the backup was made) to the second (it is gone for good) no snapshot may take more than 7 days. The plain `creationTimestamp` in that list is something else, the time of the deletion (https://docs.cloud.google.com/compute/docs/disks/manage-recycle-bin). Look again a week after the start, when the schedule has deleted its first ones. The recycle bin is a preview feature and may change.

Google's own program on the server writes down what it did, in `/root/.config/gcloud/logs` on the system disk. The values of the four secrets should not be among it: the command that fetches them prints with the attribute `private`, which "Disables log file output" (https://docs.cloud.google.com/sdk/gcloud/reference/topic/formats). UNVERIFIED: that this command uses it. It was read in an unofficial copy of Google's source only (version 562.0.0: https://github.com/twistedpair/google-cloud-sdk, `command_lib/secrets/fmt.py`; both read on 2026-12-26). The server may have another version, so look. No value is shown, only the names of files:

```bash
# on the server, after sudo -i
grep -cE '^(DEMO_PASSCODE|DEMO_SECRET|DEMO_ALERT_URL|ANTHROPIC_API_KEY)=.' /run/demo/env; find /root/.config/gcloud/logs -type f | wc -l
grep -rlaF -f <(sed -nE 's/^(DEMO_PASSCODE|DEMO_SECRET|DEMO_ALERT_URL|ANTHROPIC_API_KEY)=//p' /run/demo/env) /root/.config/gcloud; echo "ended with $?"
```

It must show `4`, a number above 0, and `ended with 1`: looked, and found nothing. `ended with 2` means that it could not look. When it names a file, do not open the demo and tell both sides: `demo-prepare` then needs the line `export CLOUDSDK_CORE_DISABLE_FILE_LOGGING=1`, and that folder is deleted.

For the mail of A7: `systemctl stop demo`, wait for the mail (up to 10 minutes), `systemctl start demo`.

**C10. The real passcode (after A8).** On the server: `systemctl restart demo`, then C1 again. It ends all test sessions. Eldon signs in with it once. In Secret Manager, destroy version 1 of `DEMO_PASSCODE`.

**C11. Five points the partner's side wants to see before the demo goes online.** On the server, after `sudo -i`:

| Point | Check | It must show |
|---|---|---|
| The service reads the header that nginx sets | `grep -h Forwarded /etc/demo/settings /etc/nginx/nginx.conf` | `DEMO_IP_HEADER=X-Forwarded-For` and `proxy_set_header X-Forwarded-For $remote_addr`. C5 has proved it from outside |
| The database lies on the mounted disk | `findmnt -no SOURCE,TARGET -T /data/demo.sqlite` | the data disk and `/data` |
| 50 USD a month at the AI provider | https://platform.claude.com/spending/spend-limits, in Eldon's browser | the workspace `Seshna demo` with a limit of 50 USD (A4) |
| Headers with underscores are dropped | `grep underscores /etc/nginx/nginx.conf` | `underscores_in_headers off;`. C5 sends one, `X_Forwarded_For`, and it changes nothing |
| gunicorn is the pinned version | `docker exec demo python -c "from importlib.metadata import version as v; print('gunicorn', v('gunicorn'))"` | `gunicorn 27.0.1` |

---

## D. Update, going back, restore, trouble

Do planned work when no judge is there. **Any restart** means up to three minutes in which the page cannot be reached. Judges stay signed in, answers and approvals stay, a message on its way must be sent again.

**New version.** Never two at once: the old one stops, then the new one starts. Name the new commit as at the start of this runbook, write it into `~/demo.env` too, do B6 and the copying of B7 with it. Then, on the server, keep what runs now. Do this once for each new version and before `install.sh`: a second time would write the new version over the copies.

```bash
sudo cp /etc/demo/image /etc/demo/image.before
sudo cp -p /usr/local/sbin/demo-firewall /etc/demo/demo-firewall.before
```

```bash
sudo sh host/install.sh DEMO_HOSTNAME 2027-06-01 NEW_IMAGE_WITH_SHA256 &&
sudo demo-firewall replace && sudo systemctl restart demo
```

The second line runs only when `install.sh` went through. It brings in new rules of `demo-firewall`, in one step (C7; every address starts its 400 MB of the day again), and then starts the new version.

When `install.sh` ends with `STOP` or an error, or when the new rules cannot be loaded, the old rules and the old version go on, but only until something restarts: the new image and the new files may be in place already. So put the old image and the old rules back at once:

```bash
sudo cp /etc/demo/image.before /etc/demo/image
sudo install -m 700 /etc/demo/demo-firewall.before /usr/local/sbin/demo-firewall
```

From then on a restart of the server brings back the old version with the old rules. When the server has restarted before you did this, and the new rules cannot be loaded, the front door waits for them and no page can be reached. (For this the try stops the three units and starts them again; it does not restart the whole machine with such rules.) Then run the same two lines, and after them:

```bash
sudo systemctl restart demo-firewall nginx demo
```

Everything else that `install.sh` had put in place by then stays new: `/etc/nginx/nginx.conf`, `demo-prepare`, `demo-watch`, the units with `nginx-restart.conf`, the files for logs and updates (`journald.conf`, `apt.conf`, `apt-timer.conf`), the address and the end day in `/etc/demo/settings`, and Debian's packages. When it was the front door that did not start, no page can be reached until the reason is gone: `journalctl -u nginx`.

Then C1, and find the reason before the next try. A new number for connections (`connlimit`) comes in with a restart of the server.

After an update that worked: C1, C2 and one walk through the pages.

**Before a changed file of this folder goes to the server,** let `try_on_linux.sh` run on GitHub. It does not start by itself: its workflow stands only on #1084, which is closed. **To start it at one named commit,** open #1084 again as a draft, merge that commit into its branch, `web-062-demo-host-try`, and push the branch: `Demo host try` then runs among the checks of #1084. GitHub does not run the pushed commit itself. It runs the merge of that branch into the branch that #1084 goes to, and it starts nothing while the two have a conflict. So three things must hold before the push:
- `git diff --stat --diff-filter=a NAMED_COMMIT HEAD` prints nothing there: that branch only adds files of its own.
- `git merge-base --is-ancestor origin/web-062-demo-host NAMED_COMMIT && echo complete` prints `complete`: the merge brings in nothing else.
- After the push `gh pr view 1084 --json mergeable` says `MERGEABLE`. The log of the run then names the pushed commit behind `HEAD is now at`.

**What limits the cost.** The budget of P3 only writes mails. These do limit it:
- **The server** is one machine with two disks and one address at a fixed price an hour. Nothing here grows by itself.
- **Traffic: never more than 200,000 MB (195 GiB) a month.** The server counts in the kernel what its front door sends to visitors and what it passes on for the container, keeps the number across a restart, and stops at the cap. That is inside the part that Google gives free, as long as nothing else on the company's account uses the Standard tier; Google's own number may be a little higher. At half of it the channel gets a message. Shortly before the end the site closes, and the phone gets another. Judges then see "This demo is closed for now" in English and Arabic, with the address to write to, on every page that they open or load again; in a page that is open already, the next thing they do fails with an error. What they wrote and approved stays. Signing in to the server works all the time. The month begins at 9:00 UTC on the 1st, a little after Google's, and then the site opens by itself.
  - The number: `cat /var/lib/demo/sent` (month and bytes, a minute old at most).
  - To open earlier, on Eldon's word: `demo-watch open`. It starts the count again. From then on traffic can cost money, about 17 USD for the next 200 GiB (0.085 USD a GiB: https://cloud.google.com/vpc/network-pricing), and the count stops it there once more.
  - One visitor's address gets 400 MB in 24 hours, so nobody uses up the month alone. Ten judges in one office fit into it on a very busy day: each comes four times with an empty browser, opens 100 pages with the data of the whole practice company, loads 20 of them anew and leaves the test phone open day and night. The try measured that day: 294 MB. Ten normal visits take 4 MB, and the files of the sign-in page for ten empty browsers 12 MB.
  - **What is left:** strangers with very many addresses can use up the month together, because the sign-in page needs no passcode. It costs nothing, the site closes, and Eldon decides whether it opens again.
  - It leaves at 100 Mbit/s at most. So a server that dies without warning forgets less than 1 GB of the count.
- **A program of somebody else inside the container** changes none of this. It has no way out but the two names, all it sends counts into the same 200,000 MB, and it cannot reach the server's rights at Google.
- **More or bigger machines by mistake:** the quotas of A2.
- **The AI:** the monthly limit of A4 at the provider, and the service's own limits before it.
- **Backups:** 3 days of one small disk.
- **What none of this stops** is somebody with the sign-in of an owner. That is why A1 asks for 2-Step Verification.
- **The last stop** is the partner's: taking the project off the billing account stops everything at once, and what is on the server may be lost.

**One visitor** loads too much or does harm. When an address has had its 400 MB, the channel gets a message and that address gets no page until a day has gone by since its first visit: the browser says that the site does not answer. On the server, after `sudo -i`:

```bash
nft list set inet demo visitors | tr ',' '\n' | grep used                                            # what each address has had since its first visit of the day
ss -Htn state established '( sport = :443 )' | awk '{print $4}' | cut -d: -f1 | sort | uniq -c | sort -rn | head   # who is connected now
```

Judges sit there: everybody starts at zero again.

```bash
nft flush set inet demo visitors
```

A stranger: shut out until the server restarts. Paste the line, then type the address when it asks, so that the address does not land in the list of past commands. The second line lets it in again:

```bash
read -rp "address: " A; iptables -I INPUT -s "$A" -j DROP
```

```bash
read -rp "address: " A; iptables -D INPUT -s "$A" -j DROP
```

These addresses are in memory only, for a day. Write them down nowhere.

**Every judge reads "The demo is busy",** and on the server `curl -s http://127.0.0.1:8080/healthz` still answers at once. Then somebody may be holding all of the front door's 3,000 places with requests that never end: nginx waits for the rest of a request as long as one byte comes every 30 seconds. One address holds 40 places with requests that announce what they send, so that takes 75 addresses. Before this limit it took 15, and it still takes 15 for somebody who writes a program of their own for it: HTTP/2 allows a request that does not announce what it sends, and of those one address holds 200. It costs nothing and harms no data. The second list above shows who is connected most (without `| head` all of them). Shut those out, one by one; about 30 seconds later their places are free. Judges' own address among them: ask before you shut it out. When there are too many, close the site ("Stop now") and open it again later.

**Going back.** `sudo cp /etc/demo/image.before /etc/demo/image && sudo systemctl restart demo`. The database needs no restore as long as a new version only adds columns, which the old one ignores (`online_store.py`). Check that for each new version before you update.

**A backup by hand before an update** is only needed when the database changes. Make it as in C9 with the name `demo-before`, and **delete it the same day**: the schedule never deletes a snapshot made by hand.

**A new setting or secret.** The end day: run `install.sh` with the new one. A secret: add a new version in Secret Manager. Then `systemctl restart demo`. A new passcode signs everybody out. To go on after the end day, set a later one, and look at the expiry of the AI key.

**The server restarts during the judging.** Nothing to do: everything starts by itself. Google moves or restarts the server when its hardware fails. Security updates come at 23:00 UTC (03:00 in Dubai), and a restart at 23:45 UTC only if one is needed. An update of Docker itself restarts the demo at 23:00.

**"The watch of the server does not work as it should" arrives.** The kernel still stops the traffic at the cap, but the closing page, the messages or the deletion of old words may be missing. The reason: `journalctl -u demo-watch -o cat | tail`. `nobody counts the traffic`: `systemctl restart demo-firewall`. `did not get out`: the address of A5, or the service behind it. `the count of the month does not start again`: it is tried again every minute, also after `demo-watch open`, and a site that was closed for the traffic opens as soon as it works. **Do not restart the server or run `demo-firewall replace` in that time** unless you must: at the turn of a month the disk still holds the old month, so each of the two starts the new month's count at zero, and up to another 200,000 MB can leave each time. When the count starts late, the traffic of the hours before it is not in it either. The message once an hour is what tells you. `another run does not end`: look with `ps aux | grep demo-watch` which one hangs, and end it. `the count does not get onto the disk`: "A disk is full" below. It comes once an hour as long as it is so. When no message gets out at all, only that log says it; that the demo itself is down, the mail of A7 says from outside.

**"The demo is down" arrives.** On the server: `systemctl status demo nginx`, `journalctl -u demo -o cat | tail -30`. Then `systemctl restart demo`. A setting that is wrong is named in the log. When Google does not answer, the start tries again every 15 seconds.

**A room of judges is locked out** after 100 wrong passcodes from their address: `systemctl restart demo` clears the count.

**A disk is full.** The service then keeps running but saves nothing new and stops asking the AI; the channel gets "the demo's database failed". `/healthz` only reads, so it can stay green and the mail may not come. The warning at 80 % comes first. Data disk: in Cloud Shell `gcloud compute disks resize demo-data --size=20GB --zone="$ZONE"`, then on the server `resize2fs /dev/disk/by-id/google-demo-data`, no restart. System disk: `docker image prune -a`, which keeps the running image.

**Restore from a backup.** Only when the database is broken, and only on Eldon's word, because a restore brings back words that a judge has deleted since, and sets the counted AI spending back. The limit of 50 USD in the Claude Console still holds. If no judge's work is worth it, start with an empty disk instead: the same steps without `--source-snapshot`, and on the server `install.sh` in the place of `mount /data`; it formats an empty disk.

```bash
# on the server
systemctl stop demo && umount /data
```

```bash
# in Cloud Shell; pick SNAPSHOT_NAME from: gcloud compute snapshots list
gcloud compute instances detach-disk demo-vm --disk=demo-data --zone="$ZONE"
gcloud compute disks create demo-data-2 --source-snapshot=SNAPSHOT_NAME --zone="$ZONE" --type="$DISK" $SPEED --resource-policies=demo-daily
gcloud compute instances attach-disk demo-vm --disk=demo-data-2 --device-name=demo-data --zone="$ZONE"
```

```bash
# on the server
mount /data && systemctl start demo
```

Then C1 and C2. Delete the broken disk within the 7 days: `gcloud compute disks delete demo-data --project="${PROJECT:?}" --zone="$ZONE"`. A backup is as the disk was at that second, as after a power cut; the database repairs itself from its own journal, which lies on the same disk (https://www.sqlite.org/howtocorrupt.html).

**A faster machine (before judges come).** Only after the partner has agreed its price. If the account is still on the free trial and its quotas are too low (P2), the upgrade comes first. In Cloud Shell: `sh ~/demo-src/services/studio/host/end.sh server`, then the same with `backups` (part E, steps 3 and 4), take the four `#` out of `~/demo.env`, and run B4 (without its first command) and B7 to B9 again. A new server counts the month's traffic from zero: note the number in `/var/lib/demo/sent` before you delete the old one, and write the same line into that file on the new one between B7 and B8. Right after that, so that it is not written over: `demo-firewall replace`, and `cat /var/lib/demo/sent` two minutes later must show at least that number.

---

## E. The end

The sign-in page promises: words are deleted 30 days after the last visit at the latest, backups 7 days later. Deleting earlier keeps the promise. **No copy of the database is made at the end.** All of it is **[first time]**.

1. **On the end day** the demo closes by itself: nobody signs in, the AI is not called. "Sign out" goes on deleting. Eldon deletes the AI key (https://platform.claude.com/keys/api-keys) and the webhook at Slack.
2. **Within 7 days**, first Eldon deletes the `A` record of A3. First, because an address that still points to a number we gave back can be taken over by a stranger.
3. Then, on Eldon's word, in Cloud Shell: the server and its disks. This cannot be undone:

```bash
sh ~/demo-src/services/studio/host/end.sh server
```

4. The backups, and the recycle bin behind them:

```bash
sh ~/demo-src/services/studio/host/end.sh backups
```

5. The address, the secrets and the project. It stops when a server, a disk or a backup is still there:

```bash
sh ~/demo-src/services/studio/host/end.sh rest
```

Each of the three shows the project and what is in it, and deletes only after you have typed the project's ID. It stops with `STOP`, and nothing is deleted, when `~/demo.env` names no project or one that is not the demo's: only the demo's project has the server's helper of B2. Each must end with `DONE`. After `NOT DONE`, or when it ends in the middle, send the same line again. Is `~/demo.env` or `~/demo-src` no longer in Cloud Shell, make `~/demo.env` again as in B1, and `~/demo-src` from the package on the Mac: upload it as in B6, then the first line of B7. [the script: tried against stand-ins for Google's answers]

**Why not only the last command:** a deleted project can be brought back for 30 days (https://docs.cloud.google.com/resource-manager/docs/creating-managing-projects), with the judges' words in it. After steps 3 and 4 nothing of theirs is in it. Google itself says that traces in its own systems are gone after about 180 days at the latest (https://docs.cloud.google.com/docs/security/deletion).

6. Remove `~/demo.env`, `~/build.yaml`, `~/demo-src` and `~/demo-src.tgz` in Cloud Shell. Look at Billing a month later: it must show zero.

---

## What was proved, and what only the real server can show

**Who can read the secrets.** Owners of the Google project, in Secret Manager. On the server the administrator alone: in `/run/demo/env` (memory), in what `docker inspect demo` prints, in Docker's own files on the system disk (`/var/lib/docker/containers`, `/var/lib/containerd`) and in a copy under `/run` (memory). Google's program keeps its own log in `/root/.config/gcloud/logs` on the same disk; C9 looks whether a secret stands there. Traces may stay on that disk after a stop, until the server is deleted; the disk is encrypted and never backed up. The try shows that no other user of the server can open any of them. So on the server nobody shows the whole answer of `docker inspect demo`, neither a person nor an AI tool: ask for one thing with `--format`, for example `docker inspect --format '{{.State.Status}}' demo`. This is the price of settings handed over as environment values; an administrator of the server could read them from Secret Manager anyway. They stand in no log, no command line, no image, no build and no backup.

**What somebody could still do** from outside: keep new visitors out for a while. Requests for a connection that nobody finishes take no place in the front door, count for no other address and are forgotten after seconds. That makes such an attack harder, and it does not end it: somebody who sends them in the name of a judge's own address, or more of them than the server's line carries, keeps new connections out as long as it lasts. Judges who are connected go on in the first case. It costs nothing and harms no data. Whether Google lets such requests through at all is UNVERIFIED. The other way is to hold all places of the front door with requests that never end: from 75 addresses, or from 15 with a program written for it (part D, "Every judge reads").

**What somebody could still do** who got a program of theirs to run in the container: read what judges wrote and the four secrets; show judges false pages; use the AI key up to its monthly limit (A4), until it is disabled; hand data out through the front door, or through the two hosts that are open to an account of their own there; use up the month's traffic, so that the site closes. They could not reach any other host, the server's administration or its rights at Google.

**The logs** stay 14 days, on the server only: event names and counts. Neither our service nor our front door writes down a visitor's address. The kernel holds it in memory for up to 24 hours, beside what that address has got (part D, "One visitor"). Google keeps for 400 days who of us changed what in the project.

**Tried on a Debian 13 machine on GitHub**, for the first time with a read-only container and behind a real front door, with stand-ins for the AI, for Google and for the phone, and with a certificate made up for the run: `install.sh` on an empty server and twice more; the front door and one judge's whole visit; wrong and invented addresses; a crowd of 3,000 requests, 4,800 silent connections, 3,000 requests at once over HTTP/2, and 70,000 requests for a connection from forged addresses; what the container can reach, also after a restart of Docker, of the firewall and of the machine; where it can write; the service and the front door killed; a second copy on the same disk; the warning at 80 %; the caps on one address and on the month; the watch on a full system disk and when it goes wrong itself; what ten judges in one office need in a whole day; "Stop now" with a new passcode; the search for secrets, addresses and words in logs and command lines.

**All of this was green in one run on 2026-12-26,** with the files of this folder as they were at `eef7302d` ([run 51978336441](https://github.com/EldonsLogic/Orrery/actions/runs/51978336441)), and with it: `demo-firewall replace`, the way back to the old rules (part D), the front door's own page for a request that it does not take (too large, broken, http on the port for https), its limit of 40 requests that send something, its word to browsers to come over https only, two runs of the watch at once, and the look into the folder of Google's program, there with a file of our own.

**Only the real server can show:** that Google's commands in part B do what is written here; the rights of the two helpers; the build at Google; the real certificate and its renewal; that Google counts traffic as the server does; whether the machine is fast enough for ten judges (C4); the real AI key; the messages in the channel (C7); the uptime mail; the backups and how long the recycle bin keeps them (C9); a night with updates.
