"use client";

import Link from "next/link";
import {
  ArrowRight,
  AudioLines,
  CheckSquare,
  FileDown,
  Languages,
  ListChecks,
  MessageSquareText,
  Mic,
  ShieldCheck,
  Sparkles,
  Upload,
  Users,
} from "lucide-react";
import { Logo } from "@/components/Logo";
import { useAuth } from "@/lib/auth";

const FEATURES = [
  {
    icon: Mic,
    title: "Live transcription",
    text: "Stream speech from your microphone and read it as it happens, with timestamps and sentence breaks. Pause and resume at any time.",
  },
  {
    icon: Languages,
    title: "Multilingual intelligence",
    text: "Automatic language detection for English, Malayalam, Hindi, Tamil and more. Translate any transcript while keeping the original.",
  },
  {
    icon: Users,
    title: "Speaker identification",
    text: "Automatic speaker diarization labels who spoke when. Rename speakers and correct any segment in one click.",
  },
  {
    icon: Sparkles,
    title: "AI meeting summaries",
    text: "Short and detailed summaries, topics, decisions, key points, problems, open questions and announcements.",
  },
  {
    icon: ListChecks,
    title: "Action items",
    text: "Tasks are pulled from the conversation with owners and deadlines only when they were actually said. Edit, complete or remove them.",
  },
  {
    icon: MessageSquareText,
    title: "Ask your recording",
    text: "Ask a question and jump to the timestamp behind the answer.",
  },
];

const STEPS = [
  { n: "01", title: "Record or upload", text: "Capture a live conversation or drop in an existing audio file." },
  { n: "02", title: "VoxAI listens", text: "Whisper transcribes, diarization finds speakers, embeddings index every segment." },
  { n: "03", title: "Act on it", text: "Read summaries, assign action items, chat with the recording and export polished reports." },
];

export default function LandingPage() {
  const { user, loading } = useAuth();
  const primaryHref = user ? "/dashboard" : "/signup";
  const primaryLabel = user ? "Open dashboard" : "Start free";

  return (
    <div className="min-h-screen bg-paper">
      <header className="sticky top-0 z-30 border-b border-line/70 bg-paper/85 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <Logo />
          <nav className="hidden items-center gap-7 text-sm text-muted md:flex">
            <a href="#features" className="transition-colors hover:text-ink">Features</a>
            <a href="#workflow" className="transition-colors hover:text-ink">How it works</a>
            <a href="#exports" className="transition-colors hover:text-ink">Exports</a>
          </nav>
          <div className="flex items-center gap-2">
            {!user && !loading && (
              <Link href="/login" className="btn btn-subtle btn-sm">
                Sign in
              </Link>
            )}
            <Link href={primaryHref} className="btn btn-primary btn-sm">
              {primaryLabel}
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      <main>
        <section className="border-b border-line bg-[radial-gradient(ellipse_at_78%_50%,#f2e5c4,transparent_60%)]">
          <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-12 sm:px-6 sm:py-16 lg:grid-cols-2 lg:gap-14 lg:py-24">
            <div className="mx-auto max-w-xl text-center lg:text-left">
              <p className="eyebrow">AI meeting notes</p>
              <h1 className="mt-5 font-display text-[clamp(2.4rem,5.2vw,4.5rem)] leading-[1.04] tracking-tight text-ink">
                Every conversation.<br />
                <em className="text-gold">Clear next steps.</em>
              </h1>
              <p className="mt-6 max-w-lg text-base leading-relaxed text-muted sm:text-lg">
                Record a meeting or upload audio. VoxAI turns it into a searchable transcript, a summary and a list of tasks with owners and deadlines.
              </p>
              <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row lg:justify-start">
                <Link href={user ? "/live" : "/signup"} className="btn btn-gold px-6 py-3">
                  <Mic className="h-4 w-4" />
                  {user ? "Start recording" : "Start recording free"}
                </Link>
                <Link href={user ? "/recordings" : "#workflow"} className="btn btn-ghost px-6 py-3">
                  {user ? "Open library" : "How it works"}
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
              <p className="mt-5 inline-flex items-center gap-2 text-xs text-muted">
                <ShieldCheck className="h-4 w-4" />
                Only you can access your recordings.
              </p>
            </div>

            <figure className="card mx-auto w-full max-w-xl overflow-hidden shadow-lift">
              <figcaption className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
                <span className="inline-flex items-center gap-2 text-sm font-semibold">
                  <AudioLines className="h-5 w-5 text-gold" /> Pilot kickoff
                </span>
                <span className="chip">Example</span>
              </figcaption>
              <div className="px-5 py-5 sm:px-7">
                <div aria-hidden="true" className="flex h-16 items-center gap-[3px]">
                  {Array.from({ length: 64 }, (_, i) => (
                    <span
                      key={i}
                      className={`flex-1 rounded-full ${i < 43 ? "bg-gold" : "bg-[#d8d1c3]"}`}
                      style={{ height: `${Math.round(8 + 89 * Math.abs(Math.sin(i * 0.23) * Math.cos(i * 1.79)))}%` }}
                    />
                  ))}
                </div>
                <div className="mt-1 flex justify-between text-xs tabular-nums text-muted">
                  <span>00:00</span><span>00:20 / 00:30</span>
                </div>
                <div className="mt-5 space-y-4 text-sm leading-relaxed">
                  <p><strong className="mr-2">Alex</strong> We’ll launch the pilot with ten users. When can we send the onboarding guide?</p>
                  <p><strong className="mr-2 text-gold-strong">Meera</strong> I’ll send the updated guide by Thursday.</p>
                </div>
              </div>
              <div className="border-t border-line bg-gold-soft/60 px-5 py-5 sm:px-7">
                <p className="eyebrow mb-3">Action item</p>
                <div className="flex gap-3">
                  <CheckSquare className="mt-0.5 h-4 w-4 shrink-0 text-gold" />
                  <div>
                    <p className="text-sm font-medium">Send the updated onboarding guide</p>
                    <p className="mt-1 text-xs text-muted">Meera · Due Thursday</p>
                  </div>
                </div>
              </div>
            </figure>
          </div>
        </section>

        {/* Features */}
        <section id="features" className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
          <div className="max-w-2xl">
            <p className="eyebrow">What VoxAI understands</p>
            <h2 className="mt-3 font-display text-3xl tracking-tight text-ink sm:text-4xl">
              More than speech-to-text. A complete voice workspace.
            </h2>
          </div>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((feature) => {
              const Icon = feature.icon;
              return (
                <article
                  key={feature.title}
                  className="card p-6"
                >
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gold-soft text-gold-strong">
                    <Icon className="h-[18px] w-[18px]" />
                  </span>
                  <h3 className="mt-4 font-medium tracking-tight text-ink">{feature.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">{feature.text}</p>
                </article>
              );
            })}
          </div>
        </section>

        {/* How it works */}
        <section id="workflow" className="border-y border-line bg-white">
          <div className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
            <div className="max-w-2xl">
              <p className="eyebrow">How it works</p>
              <h2 className="mt-3 font-display text-3xl tracking-tight text-ink sm:text-4xl">
                From voice to decisions in three steps.
              </h2>
            </div>
            <div className="mt-10 grid gap-5 md:grid-cols-3">
              {STEPS.map((step) => (
                <div key={step.n} className="rounded-2xl border border-line bg-paper p-6">
                  <p className="font-display text-2xl text-gold">{step.n}</p>
                  <h3 className="mt-3 font-medium text-ink">{step.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">{step.text}</p>
                </div>
              ))}
            </div>
            <div id="exports" className="mt-10 flex flex-col items-start justify-between gap-5 rounded-2xl border border-line bg-paper p-6 sm:flex-row sm:items-center">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gold-soft text-gold-strong">
                  <FileDown className="h-[18px] w-[18px]" />
                </span>
                <div>
                  <h3 className="font-medium text-ink">Share it the way your team works</h3>
                  <p className="mt-1 text-sm leading-relaxed text-muted">
                    Export transcripts as TXT, SRT, JSON or CSV, and polished meeting reports as PDF or DOCX — with
                    speakers, timestamps, decisions and action items.
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {["PDF", "DOCX", "SRT", "TXT", "JSON", "CSV"].map((tag) => (
                  <span key={tag} className="chip">{tag}</span>
                ))}
              </div>
            </div>
            <div className="mt-6 flex items-start gap-3 rounded-2xl border border-line bg-paper p-6">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gold-soft text-gold-strong">
                <Upload className="h-[18px] w-[18px]" />
              </span>
              <div>
                <h3 className="font-medium text-ink">Already have recordings?</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted">
                  Upload MP3, WAV, M4A, WebM, OGG or FLAC. VoxAI runs the full pipeline in the background: speech
                  recognition, speaker diarization, translation, summaries, action items and searchable embeddings.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* CTA */}
        <section className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
          <div className="relative overflow-hidden rounded-[1.75rem] bg-ink px-6 py-14 text-center sm:px-12">
            <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-gold/25 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-24 -left-16 h-72 w-72 rounded-full bg-gold/15 blur-3xl" />
            <p className="eyebrow text-gold-soft/80">VoxAI</p>
            <h2 className="mx-auto mt-3 max-w-2xl font-display text-3xl leading-tight tracking-tight text-white sm:text-4xl">
              Leave your next meeting with a plan.
            </h2>
            <p className="mx-auto mt-4 max-w-xl text-sm leading-relaxed text-white/65">
              Record with consent, keep your audio private, and let VoxAI handle the rest.
            </p>
            <Link href={primaryHref} className="btn btn-gold mt-8 px-7 py-3 text-[0.95rem]">
              {primaryLabel}
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </section>

      </main>
      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 py-8 text-xs text-faint sm:flex-row sm:px-6">
          <div className="flex items-center gap-3">
            <Logo />
          </div>
          <p>Every Conversation. Intelligently Understood.</p>
          <div className="flex items-center gap-4">
            <Link href="/privacy" className="underline-offset-2 transition-colors hover:text-ink hover:underline">
              Privacy and consent
            </Link>
            <span>Please record only with the consent of everyone involved.</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
