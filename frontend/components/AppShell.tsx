"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  CloseIcon,
  DashboardGridIcon,
  FileTextIcon,
  LogOutIcon,
  MenuIcon,
  SearchIcon,
  UploadCloudIcon,
  UserIcon,
} from "./Icons";
import { LoadingState } from "./PageStates";
import { getCurrentUser, logout } from "@/lib/api";
import type { AuthUser } from "@/lib/types";

const SIDEBAR_LINKS = [
  { href: "/dashboard", label: "Dashboard", icon: DashboardGridIcon },
  { href: "/upload", label: "Upload", icon: UploadCloudIcon },
  { href: "/documents", label: "Documents", icon: FileTextIcon },
];

interface AppShellProps {
  title: string;
  children: React.ReactNode;
}

function AppShellInner({ title, children }: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();

  const [user, setUser] = useState<AuthUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [topSearch, setTopSearch] = useState("");

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (!active) return;
      const current = getCurrentUser();
      if (!current) {
        setAuthChecked(true);
        router.replace("/login");
        return;
      }
      setUser(current);
      setAuthChecked(true);
    });
    return () => {
      active = false;
    };
  }, [router]);

  const handleLogout = () => {
    logout();
    router.push("/login");
  };

  const handleTopSearch = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = topSearch.trim();
    if (trimmed) {
      router.push(`/documents?q=${encodeURIComponent(trimmed)}`);
    } else {
      router.push("/documents");
    }
    setMobileMenuOpen(false);
  };

  if (!authChecked || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md">
          <LoadingState message="Checking session..." />
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Mobile drawer backdrop */}
      {mobileMenuOpen ? (
        <div
          aria-hidden="true"
          onClick={() => setMobileMenuOpen(false)}
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-[1px] lg:hidden"
        />
      ) : null}

      {/* Left sidebar */}
      <aside
        aria-label="Workspace sidebar"
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform duration-200 lg:translate-x-0 ${
          mobileMenuOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 px-5">
          <Link
            href="/dashboard"
            className="flex items-center gap-2.5 text-base font-bold tracking-tight text-slate-900"
            onClick={() => setMobileMenuOpen(false)}
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-xs">
              <FileTextIcon className="h-4 w-4" />
            </span>
            <span>Doc Intelligence</span>
          </Link>

          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation menu"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900 lg:hidden cursor-pointer"
          >
            <CloseIcon className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1.5 p-4">
          {SIDEBAR_LINKS.map((item) => {
            const Icon = item.icon;
            const isActive =
              item.href === "/dashboard"
                ? pathname === "/dashboard"
                : pathname === item.href ||
                  pathname.startsWith(`${item.href}/`);

            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileMenuOpen(false)}
                className={`flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all duration-150 ${
                  isActive
                    ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-xs"
                    : "text-slate-700 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-red-50 hover:text-red-700 cursor-pointer"
          >
            <LogOutIcon className="h-4 w-4 shrink-0" />
            <span>Log out</span>
          </button>
        </div>
      </aside>

      {/* Main area */}
      <div className="flex min-h-screen flex-col lg:pl-64">
        {/* h-16 matches the sidebar logo row so both bottom borders form one line;
            the inner max-w-6xl/padding matches <main> so the title lines up with content. */}
        <header className="sticky top-0 z-30 h-16 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
          <div className="mx-auto flex h-full w-full max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                aria-label="Open navigation menu"
                className="rounded-xl border border-slate-200 p-2 text-slate-700 hover:bg-slate-100 lg:hidden cursor-pointer"
              >
                <MenuIcon className="h-5 w-5" />
              </button>
              <h1 className="text-lg font-semibold tracking-tight text-slate-900 sm:text-xl">
                {title}
              </h1>
            </div>

            <div className="flex flex-1 items-center justify-end gap-3 sm:flex-initial">
              <form
                onSubmit={handleTopSearch}
                className="relative hidden w-60 md:block xl:w-72"
              >
                <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  type="search"
                  value={topSearch}
                  onChange={(e) => setTopSearch(e.target.value)}
                  aria-label="Search documents"
                  placeholder="Search supplier, invoice..."
                  className="h-10 w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </form>

              <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-indigo-100 text-indigo-700">
                  <UserIcon className="h-4 w-4" />
                </span>
                <span className="hidden max-w-[140px] truncate text-sm font-medium text-slate-800 sm:inline">
                  {user.name}
                </span>
              </div>

              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100 hover:text-slate-900 cursor-pointer"
              >
                <LogOutIcon className="h-4 w-4" />
                <span className="hidden sm:inline">Log out</span>
              </button>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}

export function AppShell({ title, children }: AppShellProps) {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
          <div className="w-full max-w-md">
            <LoadingState message="Loading workspace..." />
          </div>
        </div>
      }
    >
      <AppShellInner title={title}>{children}</AppShellInner>
    </Suspense>
  );
}
