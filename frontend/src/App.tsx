import { useEffect, useState } from "react";
import { RouterProvider, createRouter } from "@tanstack/react-router";
import { routeTree } from "./routeTree.gen";
import { AppShell, Badge, Button, Container, Group, Modal, Stack, Text, TextInput } from "@mantine/core";
import { getAnnotator, onAnnotatorChange, setAnnotator } from "./annotator";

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

// First visit: ask who is labeling. The name goes on every label, so teammates can share one server.
function NamePrompt({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const [name, setName] = useState(getAnnotator());
  const current = getAnnotator();
  const save = () => {
    if (!name.trim()) return;
    setAnnotator(name);
    onClose();
    if (getAnnotator() !== current) window.location.reload(); // every page re-fetches as the new person
  };
  return (
    <Modal opened={opened} onClose={() => current && onClose()} title="Who is labeling?" withCloseButton={!!current} closeOnClickOutside={!!current}>
      <Stack gap="sm">
        <Text size="sm" c="dimmed">
          Your labels, notes, progress and session timer are kept under this name. Teammates on the same server use their own names;
          Stats can compare any two.
        </Text>
        <TextInput
          data-autofocus
          placeholder="e.g. vivien"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && save()}
        />
        <Group justify="flex-end">
          <Button onClick={save} disabled={!name.trim()}>Start labeling</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function App() {
  const [who, setWho] = useState(getAnnotator());
  const [asking, setAsking] = useState(!getAnnotator());
  useEffect(() => onAnnotatorChange(() => setWho(getAnnotator())), []);
  return (
    <AppShell header={{ height: 52 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Button variant="subtle" onClick={() => router.navigate({ to: "/", search: { eval: undefined, view: undefined } })}>
            eval-notebook
          </Button>
          <Group gap="sm">
            <Text size="xs" c="dimmed">
              press ? on a trace for hotkeys
            </Text>
            <Badge variant="light" style={{ cursor: "pointer", textTransform: "none" }} onClick={() => setAsking(true)} title="change name">
              {who ? `labeling as ${who}` : "no name set"}
            </Badge>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container fluid>
          <RouterProvider router={router} />
        </Container>
      </AppShell.Main>
      <NamePrompt opened={asking} onClose={() => setAsking(false)} />
    </AppShell>
  );
}

export default App;
