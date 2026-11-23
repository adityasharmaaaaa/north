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

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  /** Later phases are shown, disabled, with their phase number, rather than as fake pages. */
  phase?: number;
}

// The 13 sections from SPEC §2, plus the Phase 2 Planner, Phase 3 Habits, the Phase 4 Journal
// and the Phase 5 weekly and monthly reviews.
export const NAV: NavItem[] = [
  { label: "Command Center", href: "/dashboard", icon: LayoutDashboard },
  { label: "GoalPilot", href: "/goals", icon: Target },
  { label: "Tasks", href: "/tasks", icon: SquareCheckBig },
  { label: "Calendar", href: "/calendar", icon: CalendarDays },
  { label: "Planner", href: "/planner", icon: Sparkles },
  { label: "Learning OS", href: "/learning", icon: GraduationCap },
  { label: "Deep Work", href: "/focus", icon: Timer },
  { label: "Habits", href: "/habits", icon: ListChecks },
  { label: "Projects", href: "/projects", icon: FolderKanban },
  { label: "Knowledge Hub", href: "/notes", icon: BookOpen },
  { label: "Journal", href: "/journal", icon: NotebookPen },
  { label: "Fitness", href: "/fitness", icon: Dumbbell },
  { label: "Finance", href: "/finance", icon: Wallet },
  { label: "AI Assistant", href: "/assistant", icon: Bot },
  { label: "Reviews", href: "/reviews", icon: ChartColumn },
  { label: "Analytics", href: "/analytics", icon: ChartLine },
  { label: "Settings", href: "/settings", icon: Settings },
];
