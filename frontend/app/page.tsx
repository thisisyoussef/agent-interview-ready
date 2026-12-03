import { BriefingWorkspace } from "../components/briefing-workspace";

export default async function Page({ searchParams }: {
  searchParams: Promise<{ demo?: string }>;
}) {
  const { demo } = await searchParams;
  return <BriefingWorkspace showScenarios={demo === "1"} />;
}
