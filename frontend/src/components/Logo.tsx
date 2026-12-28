import Link from "next/link";

export function Logo({ compact = false, href = "/" }: { compact?: boolean; href?: string }) {
  return (
    <Link href={href} className="inline-flex items-center gap-2.5" aria-label="VoxAI home">
      <span className="relative flex h-9 w-9 items-center justify-center overflow-hidden rounded-xl bg-ink">
        <span className="flex h-4 items-end gap-[2.5px]">
          <span className="h-2 w-[2.5px] rounded-full bg-gold-soft" />
          <span className="h-4 w-[2.5px] rounded-full bg-gold" />
          <span className="h-3 w-[2.5px] rounded-full bg-gold-soft" />
          <span className="h-[7px] w-[2.5px] rounded-full bg-gold" />
        </span>
      </span>
      {!compact && (
        <span className="text-[1.05rem] font-semibold tracking-tight text-ink">
          Vox<span className="text-gold">AI</span>
        </span>
      )}
    </Link>
  );
}
