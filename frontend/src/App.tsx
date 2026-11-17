import { Link, Route, Routes } from "react-router";
import { ImportButton } from "./components/ImportButton";
import { Logo } from "./components/Logo";
import { LibraryPage } from "./pages/LibraryPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { VideoPage } from "./pages/VideoPage";

export function App() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-30 border-b border-white/[.06] bg-zinc-950/70 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <Link to="/" aria-label="Kairos — início">
            <Logo />
          </Link>
          <ImportButton />
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6">
        <Routes>
          <Route path="/" element={<LibraryPage />} />
          <Route path="/videos/:videoId" element={<VideoPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </main>

      <footer className="border-t border-white/[.06] py-6 text-center text-xs text-zinc-600">
        Kairos · Whisper + funil local + Claude · código aberto
      </footer>
    </div>
  );
}
