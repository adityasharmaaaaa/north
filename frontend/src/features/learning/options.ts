import type { Tone } from "@/components/ui/badge";

import type { Resource, SubjectColor, TopicStatus } from "./api";

/** SPEC §7's starting list, offered as one-click subjects. */
export const SUGGESTED_SUBJECTS: { name: string; color: SubjectColor }[] = [
  { name: "Mathematics", color: "slate" },
  { name: "Probability and Statistics", color: "plum" },
  { name: "Linear Algebra", color: "slate" },
  { name: "Quantitative Finance", color: "amber" },
  { name: "C++", color: "clay" },
  { name: "Python", color: "teal" },
  { name: "Linux and Bash", color: "sage" },
  { name: "Operating Systems", color: "clay" },
  { name: "Computer Networks", color: "teal" },
  { name: "PostgreSQL", color: "slate" },
  { name: "Kafka", color: "sage" },
  { name: "Distributed Systems", color: "plum" },
  { name: "Machine Learning", color: "amber" },
  { name: "LLMs and AI", color: "teal" },
];

export const SUBJECT_COLORS: SubjectColor[] = ["amber", "sage", "clay", "slate", "plum", "teal"];

/** Full class names (Tailwind only sees literal strings). */
export const SWATCH: Record<SubjectColor, string> = {
  amber: "bg-subject-amber",
  sage: "bg-subject-sage",
  clay: "bg-subject-clay",
  slate: "bg-subject-slate",
  plum: "bg-subject-plum",
  teal: "bg-subject-teal",
};

export const TOPIC_STATUSES: { value: TopicStatus; label: string; tone: Tone }[] = [
  { value: "not_started", label: "Not started", tone: "neutral" },
  { value: "learning", label: "Learning", tone: "accent" },
  { value: "completed", label: "Completed", tone: "success" },
];

export const STATUS_LABEL: Record<TopicStatus, string> = {
  not_started: "Not started",
  learning: "Learning",
  completed: "Completed",
};

export const RESOURCE_KINDS: { value: Resource["kind"]; label: string }[] = [
  { value: "book", label: "Book" },
  { value: "course", label: "Course" },
  { value: "video", label: "Video" },
  { value: "article", label: "Article" },
  { value: "problem_set", label: "Problem set" },
  { value: "other", label: "Other" },
];

export const CONFIDENCE_LABEL = ["", "Shaky", "Basic", "Okay", "Solid", "Mastered"] as const;
