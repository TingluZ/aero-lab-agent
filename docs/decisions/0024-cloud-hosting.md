# 24. Hosting: Cloud Run, Supabase PostgreSQL, Vercel

Date: 2026-12-31 · Status: accepted

**Context.** The demo has to run for about $10 a month including LLM use (decision 0023). The
API needs 2 GB at least (one GNN prediction peaks at 1.2 GB, plus ~100 MB per cached airfoil)
and real CPU: a new airfoil takes 34 s on one core, 22 s on two, 16 s on four. Traffic will be
low and bursty. OpenFOAM runs take minutes on several cores.

**Options** (prices checked 2026-12-30).
1. Google Cloud Run for the API, Supabase for PostgreSQL, Vercel for the frontend. Billed per
   request-second; the free tier is 180,000 vCPU-seconds and 360,000 GiB-seconds a month; full
   CPU during a request; scales to zero. Solver runs later as Cloud Run jobs (240,000 free
   vCPU-seconds, then $0.000018 per vCPU-second).
2. A Hugging Face PRO Docker Space ($9 a month fixed, 2 vCPU, 16 GB): predictable, but no room
   for OpenFOAM in the budget, sleeps when idle, no persistent disk.
3. Oracle Cloud Always Free VM (2 ARM cores, 12 GB): free and runs Docker Compose, but idle VMs
   get reclaimed and capacity is hard to get.
Ruled out: Fly.io (a fresh shared-CPU machine bursts for 5 s, then runs at 6.25 % of a core;
always-on 2 GB is $13.39), Vercel functions for the API (1 vCPU, 2 GB, no shared cache, no
worker), Hetzner (cheap plans unavailable), DigitalOcean (4 GB at $24).

**Decision.** Option 1 (the owner's choice). The image downloads the GNN at build time; field
files and uploads live in a Cloud Storage bucket mounted at `/data`, because an instance's disk
goes when it scales to zero; the database is reached through Supabase's session pooler, the only
IPv4 path on the free plan; one instance at most, 2 CPUs, 4 GB, concurrency 8. A scheduled
GitHub Action calls `/health`, which runs one query, so Supabase doesn't pause the project.
OpenFOAM is switched off (`OPENFOAM_ENABLED=false`) until the solver job exists, so no run waits
forever in the queue. Steps: `docs/deploy.md`.

**Why.** Expected use fits the free tiers, so the running cost is about the LLM's (cents); the
one-instance cap bounds the worst case. A bucket mount keeps the code's file paths unchanged.
