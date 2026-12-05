// Code-based routes (kept from the template; not generated despite the file name).
import { createRoute, createRootRoute, Outlet } from "@tanstack/react-router";
import { IndexPage } from "./pages/Evals";
import { EvaluatePage } from "./pages/EvalDetails";
import { StatsPage } from "./pages/Stats";
import { ExperimentsPage } from "./pages/Experiments";
import React from "react";

const rootRoute = createRootRoute({
  component: () => React.createElement(Outlet),
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: IndexPage,
  validateSearch: (s: Record<string, unknown>) => ({ eval: typeof s.eval === "string" ? s.eval : undefined }),
});

const evaluateRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/evaluate/$evalName/$traceId",
  component: EvaluatePage,
});

const statsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/stats/$evalName",
  component: StatsPage,
});

const experimentsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/experiments/$evalName",
  component: ExperimentsPage,
});

export const routeTree = rootRoute.addChildren([indexRoute, evaluateRoute, statsRoute, experimentsRoute]);
