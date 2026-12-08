import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Suspense, lazy } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { SourceProvider } from "./components/Source";
import { Skeleton, WakingBanner } from "./components/ui";
import { LangProvider } from "./i18n";
import Home from "./pages/Home";
import NotFound from "./pages/NotFound";

const Workspace = lazy(() => import("./pages/Workspace"));
const Sitrep = lazy(() => import("./pages/Sitrep"));
const Validate = lazy(() => import("./pages/Validate"));
const RunStatus = lazy(() => import("./pages/RunStatus"));
const About = lazy(() => import("./pages/About"));

const client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

export default function App() {
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <LangProvider>
          <SourceProvider>
            <WakingBanner />
            <Suspense fallback={<div className="p-6"><Skeleton className="h-40" /></div>}>
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/e/:slug" element={<Workspace />} />
                <Route path="/e/:slug/sitrep" element={<Sitrep />} />
                <Route path="/e/:slug/validate" element={<Validate />} />
                <Route path="/runs/:id" element={<RunStatus />} />
                <Route path="/about" element={<About />} />
                <Route path="*" element={<NotFound />} />
              </Routes>
            </Suspense>
          </SourceProvider>
        </LangProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}