"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { reviewEdge } from "@/lib/api";

export default function ReviewActions({ edgeId }: { edgeId: number }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  function submit(action: "accept" | "reject") {
    setError(null);
    setDone(null);
    startTransition(async () => {
      try {
        const result = await reviewEdge(edgeId, action);
        setDone(result.status);
        router.refresh();
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "review action failed");
      }
    });
  }

  if (done) {
    return <div className="ii-reviewMeta">edge {done}. Reloading evidence…</div>;
  }

  return (
    <div className="ii-reviewActions">
      <button
        type="button"
        className="ii-reviewButton ii-reviewButtonAccept"
        disabled={pending}
        onClick={() => submit("accept")}
      >
        {pending ? "saving…" : "accept"}
      </button>
      <button
        type="button"
        className="ii-reviewButton ii-reviewButtonReject"
        disabled={pending}
        onClick={() => submit("reject")}
      >
        reject
      </button>
      {error && <span className="ii-reviewError">{error}</span>}
    </div>
  );
}
