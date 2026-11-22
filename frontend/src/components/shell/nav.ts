import {
  BookOpen,
  Bot,
  CalendarDays,
  ChartColumn,
  Dumbbell,
  FolderKanban,
  GraduationCap,
  LayoutDashboard,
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

// The 13 sections from SPEC §2, plus the Phase 2 Planner.
export const NAV: NavItem[] = [
  { label: "Command Center", href: "/dashboard", icon: LayoutDashboard },
  { label: "GoalPilot", href: "/goals", icon: Target },
  { label: "Tasks", href: "/tasks", icon: SquareCheckBig },
  { label: "Calendar", href: "/calendar", icon: CalendarDays },
  { label: "Planner", href: "/planner", icon: Sparkles },
  { label: "Learning OS", href: "/learning", icon: GraduationCap, phase: 3 },
  { label: "Deep Work", href: "/focus", icon: Timer, phase: 3 },
  { label: "Projects", href: "/projects", icon: FolderKanban, phase: 4 },
  { label: "Fitness", href: "/fitness", icon: Dumbbell, phase: 4 },
  { label: "Finance", href: "/finance", icon: Wallet, phase: 4 },
  { label: "Knowledge Hub", href: "/knowledge", icon: BookOpen, phase: 4 },
  { label: "AI Assistant", href: "/assistant", icon: Bot, phase: 5 },
  { label: "Analytics & Reviews", href: "/analytics", icon: ChartColumn, phase: 5 },
  { label: "Settings", href: "/settings", icon: Settings },
];
