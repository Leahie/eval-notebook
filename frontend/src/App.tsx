import { RouterProvider, createRouter } from "@tanstack/react-router";
import { routeTree } from "./routeTree.gen";
import { AppShell, Button, Container, Group, Text } from "@mantine/core";

// Set up a Router instance
export const router = createRouter({
  routeTree,
  defaultPreload: "intent",
  context: undefined,
});

// Register things for typesafety
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

function App() {
  return (
    <AppShell header={{ height: 52 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Button variant="subtle" onClick={() => router.navigate({ to: "/", search: { eval: undefined } })}>
            eval-notebook
          </Button>
          <Text size="xs" c="dimmed">
            press ? on a trace for hotkeys
          </Text>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container fluid>
          <RouterProvider router={router} />
        </Container>
      </AppShell.Main>
    </AppShell>
  );
}

export default App;
