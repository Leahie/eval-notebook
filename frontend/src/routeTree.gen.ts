// Code-based routes (kept from the template; not generated despite the file name).
import { createRoute, createRootRoute, Outlet } from "@tanstack/react-router";
import { IndexPage } from "./pages/Evals";
import { EvaluatePage } from "./pages/EvalDetails";
import { StatsPage } from "./pages/Stats";
import { GroupPage } from "./pages/GroupDetails";
import { ExperimentsPage } from "./pages/Experiments";
import React from "react";

const rootRoute = createRootRoute({
  component: () => React.createElement(Outlet),
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: IndexPage,
  validateSearch: (s: Record<string, unknown>) => ({
    eval: typeof s.eval === "string" ? s.eval : undefined,
    view: s.view === "groups" ? ("groups" as const) : undefined,
  }),
});

const groupRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/group/$evalName/$groupId",
  component: GroupPage,
});

const evaluateRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/evaluate/$evalName/$traceId",
  component: EvaluatePage,
});

const experimentsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/experiments/$evalName",
  component: ExperimentsPage,
});

const statsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/stats/$evalName",
  component: StatsPage,
});

export const routeTree = rootRoute.addChildren([indexRoute, evaluateRoute, groupRoute, experimentsRoute, statsRoute]);
