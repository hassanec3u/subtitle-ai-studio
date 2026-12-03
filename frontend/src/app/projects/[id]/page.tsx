import { ProjectSubtitlesView } from "@/components/editor/ProjectSubtitlesView";

export default async function ProjectDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ProjectSubtitlesView projectId={id} />;
}
