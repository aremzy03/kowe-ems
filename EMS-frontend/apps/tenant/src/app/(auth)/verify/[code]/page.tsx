import { VerifyTranscript } from "@/components/transcripts/VerifyTranscript";

export default async function VerifyCodePage({ params }: { params: Promise<{ code: string }> }) {
  const { code } = await params;
  return <VerifyTranscript code={decodeURIComponent(code)} />;
}
