import { redirect } from "next/navigation";

/** The old results URL predates the sector-first IA. Keep it as a stable alias. */
export default function ResultsPage() {
  redirect("/sectors");
}
