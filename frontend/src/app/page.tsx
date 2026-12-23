"use client";

import Link from "next/link";
import { motion } from "framer-motion";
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
    title: "Action items that stay honest",
    text: "Tasks are pulled from the conversation with owners and deadlines only when they were actually said. Edit, complete or remove them.",
  },
  {
    icon: MessageSquareText,
    title: "Ask your recording",
    text: "A retrieval-augmented assistant answers questions from the transcript and cites the exact timestamp it used.",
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
              <Link href="/login" className="btn btn-subtle hidden sm:inline-flex">
                Sign in
              </Link>
            )}
            <Link href={primaryHref} className="btn btn-primary btn-sm sm:btn">
              {primaryLabel}
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute -top-40 left-1/2 h-[520px] w-[820px] -translate-x-1/2 rounded-full bg-gold-soft/70 blur-3xl" />
        <div className="relative mx-auto max-w-6xl px-4 pb-16 pt-16 sm:px-6 sm:pt-24">
          <div className="mx-auto max-w-3xl text-center">
            <motion.p
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5 }}
              className="eyebrow"
            >
              Voice intelligence platform
            </motion.p>
            <motion.h1
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.05 }}
              className="mt-4 font-display text-[2.5rem] leading-[1.08] tracking-tight text-ink sm:text-6xl"
            >
              Every Conversation.
              <br />
              <span className="text-gold">Intelligently Understood.</span>
            </motion.h1>
            <motion.p
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.12 }}
              className="mx-auto mt-6 max-w-2xl text-[0.98rem] leading-relaxed text-muted sm:text-lg"
            >
              VoxAI records, transcribes, identifies speakers, translates and summarises your meetings — then turns
              them into decisions, action items and answers you can search.
            </motion.p>
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.18 }}
              className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row"
            >
              <Link href={primaryHref} className="btn btn-gold w-full px-6 py-3 text-[0.95rem] sm:w-auto">
                <Mic className="h-4 w-4" />
                {user ? "Open dashboard" : "Start recording free"}
              </Link>
              <Link href="/login" className="btn btn-ghost w-full px-6 py-3 text-[0.95rem] sm:w-auto">
                Sign in to your library
              </Link>
            </motion.div>
            <p className="mt-5 inline-flex items-center gap-1.5 text-xs text-faint">
              <ShieldCheck className="h-3.5 w-3.5" />
              Private by default · No public recordings · Clear recording indicator
            </p>
          </div>

          {/* Product preview */}
          <motion.div
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.28 }}
            className="card mx-auto mt-16 max-w-4xl overflow-hidden p-0 shadow-lift"
          >
            <div className="flex items-center gap-2 border-b border-line bg-paper px-4 py-2.5">
              <span className="h-2.5 w-2.5 rounded-full bg-[#e7dad4]" />
              <span className="h-2.5 w-2.5 rounded-full bg-[#efe6c9]" />
              <span className="h-2.5 w-2.5 rounded-full bg-[#d5e6d8]" />
              <span className="ml-3 text-[0.7rem] font-medium text-faint">VoxAI · Client discovery call</span>
            </div>
            <div className="grid gap-0 md:grid-cols-[1.15fr_0.85fr]">
              <div className="border-b border-line p-5 md:border-b-0 md:border-r">
                <div className="mb-4 flex items-center justify-between">
                  <span className="chip chip-gold">
                    <AudioLines className="h-3 w-3" />
                    Live
                  </span>
                  <span className="text-xs tabular-nums text-faint">12:48</span>
                </div>
                <div className="flex items-end gap-1">
                  {[18, 36, 54, 30, 72, 90, 60, 42, 84, 66, 28, 48, 76, 92, 58, 34, 68, 50, 80, 44, 22, 62, 74, 38].map(
                    (h, i) => (
                      <motion.span
                        key={i}
                        className="w-1 flex-1 rounded-full bg-gold"
                        initial={{ height: 6, opacity: 0.35 }}
                        animate={{ height: [h * 0.45, h, h * 0.6, h * 0.9, h * 0.4], opacity: [0.45, 0.95, 0.55, 0.85, 0.45] }}
                        transition={{ duration: 2.4, repeat: Infinity, delay: i * 0.06, ease: "easeInOut" }}
                        style={{ minHeight: 4 }}
                      />
                    ),
                  )}
                </div>
                <div className="mt-6 space-y-3 text-[0.82rem] leading-relaxed">
                  <p>
                    <span className="mr-2 text-[0.72rem] tabular-nums text-faint">00:14</span>
                    <span className="font-semibold text-ink">Speaker 1</span>
                    <span className="text-muted"> — Let us confirm the rollout timeline before we close.</span>
                  </p>
                  <p className="rounded-xl bg-gold-soft/60 px-3 py-2">
                    <span className="mr-2 text-[0.72rem] tabular-nums text-gold-strong">00:19</span>
                    <span className="font-semibold text-ink">Speaker 2</span>
                    <span className="text-muted"> — Meera will send the updated onboarding guide by Thursday.</span>
                  </p>
                  <p>
                    <span className="mr-2 text-[0.72rem] tabular-nums text-faint">00:27</span>
                    <span className="font-semibold text-ink">Speaker 1</span>
                    <span className="text-muted"> — We have decided to launch the pilot with ten users.</span>
                  </p>
                </div>
              </div>
              <div className="space-y-4 p-5">
                <div>
                  <p className="eyebrow mb-1.5">Summary</p>
                  <p className="text-[0.82rem] leading-relaxed text-muted">
                    The team confirmed the pilot rollout with ten users and assigned ownership for the onboarding
                    guide.
                  </p>
                </div>
                <div>
                  <p className="eyebrow mb-1.5">Decisions</p>
                  <ul className="space-y-1.5 text-[0.82rem] text-muted">
                    <li className="flex gap-2"><span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-gold" />Launch pilot with ten users</li>
                    <li className="flex gap-2"><span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-gold" />Keep weekly check-ins on Fridays</li>
                  </ul>
                </div>
                <div>
                  <p className="eyebrow mb-1.5">Action items</p>
                  <div className="space-y-2 text-[0.82rem]">
                    <div className="flex items-start gap-2 rounded-xl border border-line px-3 py-2">
                      <CheckSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold" />
                      <div>
                        <p className="font-medium text-ink">Send updated onboarding guide</p>
                        <p className="text-[0.72rem] text-faint">Meera · Thursday</p>
                      </div>
                    </div>
                    <div className="flex items-start gap-2 rounded-xl border border-line px-3 py-2">
                      <CheckSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-faint" />
                      <div>
                        <p className="font-medium text-ink">Prepare pilot user list</p>
                        <p className="text-[0.72rem] text-faint">Owner not mentioned</p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </motion.div>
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
          {FEATURES.map((feature, index) => {
            const Icon = feature.icon;
            return (
              <motion.article
                key={feature.title}
                initial={{ opacity: 0, y: 16 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: "-60px" }}
                transition={{ duration: 0.45, delay: index * 0.05 }}
                className="card p-6 transition-transform duration-200 hover:-translate-y-1"
              >
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gold-soft text-gold-strong">
                  <Icon className="h-[18px] w-[18px]" />
                </span>
                <h3 className="mt-4 font-medium tracking-tight text-ink">{feature.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{feature.text}</p>
              </motion.article>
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
            Your next meeting can end with a summary, not a to-do list.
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
