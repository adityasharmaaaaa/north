import {
  BookOpen,
  Bot,
  CalendarDays,
  ChartColumn,
  ChartLine,
  Dumbbell,
  FolderKanban,
  GraduationCap,
  LayoutDashboard,
  ListChecks,
  NotebookPen,
  type LucideIcon,
  Settings,
  Sparkles,
  SquareCheckBig,
  Target,
  Timer,
  Wallet,
} from "lucide-react";

export type NavGroup = "Plan" | "Execute" | "Reflect" | "Life" | "System";

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  group: NavGroup;
  /** Later phases are shown, disabled, with their phase number, rather than as fake pages. */
  phase?: number;
}

// The 13 sections from SPEC §2, plus the Phase 2 Planner, Phase 3 Habits, the Phase 4 Journal
// and the Phase 5 weekly and monthly reviews.
export const NAV: NavItem[] = [
  { label: "Command Center", href: "/dashboard", icon: LayoutDashboard, group: "Plan" },
  { label: "GoalPilot", href: "/goals", icon: Target, group: "Plan" },
  { label: "Tasks", href: "/tasks", icon: SquareCheckBig, group: "Plan" },
  { label: "Calendar", href: "/calendar", icon: CalendarDays, group: "Plan" },
  { label: "Planner", href: "/planner", icon: Sparkles, group: "Plan" },
  { label: "Learning OS", href: "/learning", icon: GraduationCap, group: "Execute" },
  { label: "Deep Work", href: "/focus", icon: Timer, group: "Execute" },
  { label: "Habits", href: "/habits", icon: ListChecks, group: "Execute" },
  { label: "Projects", href: "/projects", icon: FolderKanban, group: "Execute" },
  { label: "Knowledge Hub", href: "/notes", icon: BookOpen, group: "Reflect" },
  { label: "Journal", href: "/journal", icon: NotebookPen, group: "Reflect" },
  { label: "Reviews", href: "/reviews", icon: ChartColumn, group: "Reflect" },
  { label: "Analytics", href: "/analytics", icon: ChartLine, group: "Reflect" },
  { label: "Fitness", href: "/fitness", icon: Dumbbell, group: "Life" },
  { label: "Finance", href: "/finance", icon: Wallet, group: "Life" },
  { label: "AI Assistant", href: "/assistant", icon: Bot, group: "System" },
  { label: "Settings", href: "/settings", icon: Settings, group: "System" },
];
