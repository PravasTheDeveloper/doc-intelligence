import { Suspense } from "react";
import { AppShell } from "@/components/AppShell";
import { DocumentDetailClient } from "@/components/DocumentDetailClient";
import { LoadingState } from "@/components/PageStates";

export default function DocumentDetailPage() {
  return (
    <AppShell title="Document detail">
      <Suspense fallback={<LoadingState message="Loading document details..." />}>
        <DocumentDetailClient />
      </Suspense>
    </AppShell>
  );
}
