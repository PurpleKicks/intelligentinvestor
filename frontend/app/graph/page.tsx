import { redirect } from "next/navigation";
import { connection } from "next/server";

export const instant = false;

/** The graph is now a within-sector view; the bare /graph route defaults to health care. */
export default async function GraphRedirect({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  await connection();
  const params = await searchParams;
  const anchor = params.anchor;
  const qs = typeof anchor === "string" && anchor ? `?anchor=${encodeURIComponent(anchor)}` : "";
  redirect(`/sectors/health_care/graph${qs}`);
}
