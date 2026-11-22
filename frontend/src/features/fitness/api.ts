"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type Exercise = S["ExerciseOut"];
export type ExerciseKind = S["ExerciseKind"];
export type MuscleGroup = S["MuscleGroup"];
export type Routine = S["RoutineOut"];
export type WorkoutSummary = S["WorkoutSummary"];
export type WorkoutDetail = S["WorkoutDetail"];
export type WorkoutExercise = S["WorkoutExercise"];
export type WorkoutSet = S["SetOut"];
export type Run = S["RunOut"];
export type Meal = S["MealOut"];
export type SavedMeal = S["SavedMealOut"];
export type FitnessToday = S["FitnessToday"];
export type FitnessInsights = S["FitnessInsights"];
export type Targets = S["TargetsOut"];
export type Body = S["BodyOut"];

/** Fitness feeds the dashboard, the journal's day summary and (through the workout goal)
 * goal health, so every write refreshes those. */
export function invalidateFitness(qc: QueryClient) {
  return Promise.all(
    ["fitness", "dashboard", "journal", "goals", "goal"].map((k) => qc.invalidateQueries({ queryKey: [k] })),
  );
}

export function useFitnessToday() {
  return useQuery({
    queryKey: ["fitness", "today"],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/today")),
  });
}

export function useFitnessInsights(weeks: number) {
  return useQuery({
    queryKey: ["fitness", "insights", weeks],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/insights", { params: { query: { weeks } } })),
  });
}

export function useExercises(includeArchived = false) {
  return useQuery({
    queryKey: ["fitness", "exercises", includeArchived],
    queryFn: () =>
      unwrap(api.GET("/api/v1/fitness/exercises", { params: { query: { include_archived: includeArchived } } })),
  });
}

export function useRoutines() {
  return useQuery({
    queryKey: ["fitness", "routines"],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/routines")),
  });
}

export function useWorkouts(limit = 30) {
  return useQuery({
    queryKey: ["fitness", "workouts", limit],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/workouts", { params: { query: { limit } } })),
  });
}

export function useWorkout(id: string) {
  return useQuery({
    queryKey: ["fitness", "workout", id],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/workouts/{workout_id}", { params: { path: { workout_id: id } } })),
  });
}

export function useRuns() {
  return useQuery({
    queryKey: ["fitness", "runs"],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/runs")),
  });
}

export function useSavedMeals() {
  return useQuery({
    queryKey: ["fitness", "saved-meals"],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/saved-meals")),
  });
}

export function useFitnessMutations() {
  const qc = useQueryClient();
  const done = () => invalidateFitness(qc);
  const wid = (id: string) => ({ params: { path: { workout_id: id } } });
  return {
    startWorkout: useMutation({
      mutationFn: (body: S["WorkoutCreate"]) => unwrap(api.POST("/api/v1/fitness/workouts", { body })),
      onSuccess: done,
    }),
    updateWorkout: useMutation({
      mutationFn: ({ id, ...body }: S["WorkoutPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/fitness/workouts/{workout_id}", { ...wid(id), body })),
      onSuccess: done,
    }),
    deleteWorkout: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/fitness/workouts/{workout_id}", wid(id))),
      onSuccess: done,
    }),
    addSet: useMutation({
      mutationFn: ({ workoutId, ...body }: S["SetCreate"] & { workoutId: string }) =>
        unwrap(api.POST("/api/v1/fitness/workouts/{workout_id}/sets", { ...wid(workoutId), body })),
      onSuccess: done,
    }),
    updateSet: useMutation({
      mutationFn: ({ id, ...body }: S["SetPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/fitness/sets/{set_id}", { params: { path: { set_id: id } }, body })),
      onSuccess: done,
    }),
    deleteSet: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/fitness/sets/{set_id}", { params: { path: { set_id: id } } })),
      onSuccess: done,
    }),
    logRun: useMutation({
      mutationFn: (body: S["RunCreate"]) => unwrap(api.POST("/api/v1/fitness/runs", { body })),
      onSuccess: done,
    }),
    deleteRun: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/fitness/runs/{run_id}", { params: { path: { run_id: id } } })),
      onSuccess: done,
    }),
    logMeal: useMutation({
      mutationFn: (body: S["MealCreate"]) => unwrap(api.POST("/api/v1/fitness/meals", { body })),
      onSuccess: done,
    }),
    deleteMeal: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/fitness/meals/{meal_id}", { params: { path: { meal_id: id } } })),
      onSuccess: done,
    }),
    logSavedMeal: useMutation({
      mutationFn: (id: string) =>
        unwrap(
          api.POST("/api/v1/fitness/saved-meals/{saved_id}/log", { params: { path: { saved_id: id } }, body: {} }),
        ),
      onSuccess: done,
    }),
    deleteSavedMeal: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/fitness/saved-meals/{saved_id}", { params: { path: { saved_id: id } } })),
      onSuccess: done,
    }),
    setWater: useMutation({
      mutationFn: ({ day, ml }: { day: string; ml: number }) =>
        unwrap(api.PUT("/api/v1/fitness/water/{day}", { params: { path: { day } }, body: { ml } })),
      onSuccess: done,
    }),
    putBody: useMutation({
      mutationFn: ({ day, ...body }: S["BodyIn"] & { day: string }) =>
        unwrap(api.PUT("/api/v1/fitness/body/{day}", { params: { path: { day } }, body })),
      onSuccess: done,
    }),
    updateTargets: useMutation({
      mutationFn: (body: S["TargetsPatch"]) => unwrap(api.PATCH("/api/v1/fitness/targets", { body })),
      onSuccess: done,
    }),
    createExercise: useMutation({
      mutationFn: (body: S["ExerciseCreate"]) => unwrap(api.POST("/api/v1/fitness/exercises", { body })),
      onSuccess: done,
    }),
    updateExercise: useMutation({
      mutationFn: ({ id, ...body }: S["ExercisePatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/fitness/exercises/{exercise_id}", { params: { path: { exercise_id: id } }, body })),
      onSuccess: done,
    }),
    createRoutine: useMutation({
      mutationFn: (body: S["RoutineCreate"]) => unwrap(api.POST("/api/v1/fitness/routines", { body })),
      onSuccess: done,
    }),
    updateRoutine: useMutation({
      mutationFn: ({ id, ...body }: S["RoutinePatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/fitness/routines/{routine_id}", { params: { path: { routine_id: id } }, body })),
      onSuccess: done,
    }),
    deleteRoutine: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/fitness/routines/{routine_id}", { params: { path: { routine_id: id } } })),
      onSuccess: done,
    }),
  };
}
