import { SeriesDetailView } from "@/components/series/SeriesDetailView";

export default async function SeriesDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <SeriesDetailView seriesId={id} />;
}
