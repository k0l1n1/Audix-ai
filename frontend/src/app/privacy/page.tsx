import Link from "next/link";
import { Logo } from "@/components/Logo";

export const metadata = {
  title: "Privacy and recording consent",
  description: "How VoxAI handles your audio, transcripts and account data.",
};

export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-paper">
      <header className="border-b border-line/70 bg-paper/85">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-4 py-3.5 sm:px-6">
          <Link href="/" aria-label="VoxAI home">
            <Logo />
          </Link>
          <Link href="/" className="btn btn-subtle btn-sm">
            Back to home
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <p className="eyebrow">Trust</p>
        <h1 className="mt-3 font-display text-3xl tracking-tight text-ink sm:text-4xl">
          Privacy and recording consent
        </h1>
        <p className="mt-4 text-sm leading-relaxed text-muted">
          VoxAI handles conversations, so privacy is part of the product, not an afterthought. These are the
          rules the app follows.
        </p>

        <div className="mt-8 space-y-5">
          <section className="card p-6">
            <h2 className="font-medium text-ink">Your audio stays private</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Every recording belongs to one account. Audio is served only through signed-in endpoints. Nothing
              is ever made public by the app, and there are no public share links.
            </p>
          </section>
          <section className="card p-6">
            <h2 className="font-medium text-ink">Record only with consent</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Ask every participant before you record. The live screen shows a clear recording banner and warns
              you before you leave an active session.
            </p>
          </section>
          <section className="card p-6">
            <h2 className="font-medium text-ink">What is stored</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Your account details (name, email, hashed password), the recordings you upload or capture, the
              transcript, speakers, summaries, action items, chat history and folders you create.
            </p>
          </section>
          <section className="card p-6">
            <h2 className="font-medium text-ink">Who processes it</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Processing depends on how the instance is configured. Local transcription and diarization run on
              the VoxAI server. When an AI provider is configured, transcript text is sent to that provider for
              summaries, action items, translation, chat and embeddings. The dashboard shows when no AI model
              is configured.
            </p>
          </section>
          <section className="card p-6">
            <h2 className="font-medium text-ink">Your controls</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Download every record of your account as JSON from the dashboard, delete single recordings with
              their audio, or delete your whole account and all recordings. Deletion removes the audio file and
              the database rows.
            </p>
          </section>
          <section className="card p-6">
            <h2 className="font-medium text-ink">Keeping an instance secure</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Self-hosted operators must set a strong JWT secret and keep API keys in environment variables,
              never in the repository. This page describes the app default behavior; an operator can add their
              own terms on top.
            </p>
          </section>
        </div>

        <p className="mt-8 text-xs text-faint">
          This page explains the app behavior in plain language. It is not legal advice.
        </p>
      </main>
    </div>
  );
}
