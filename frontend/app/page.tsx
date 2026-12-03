import { BriefingWorkspace } from "../components/briefing-workspace";

export default async function Page({ searchParams }: {
  searchParams: Promise<{ demo?: string }>;
}) {
  const { demo } = await searchParams;
  const hostedBackend = Boolean(process.env.BRIEFING_API_URL && process.env.BRIEFING_API_TOKEN);
  return <BriefingWorkspace hostedDemo={hostedBackend} showScenarios={demo === "saved" || (demo === "1" && !hostedBackend)} />;
}
