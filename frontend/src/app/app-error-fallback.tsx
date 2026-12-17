import { Alert, Button, Container, Stack, Text } from "@mantine/core";
import type { FallbackProps } from "react-error-boundary";

type AppErrorFallbackProps = Pick<FallbackProps, "error" | "resetErrorBoundary">;

/** 描画中のエラーの代わりに、汎用の文言と再試行のボタンを出す（throw された値は出さない） */
export const AppErrorFallback = ({ resetErrorBoundary }: AppErrorFallbackProps) => (
  <Container size="sm" py="xl">
    <Stack gap="md">
      <Alert variant="light" color="red" title="画面を表示できません" data-element="render_error">
        <Text size="sm">再試行で解消しない場合は、ページを再読み込みしてください。</Text>
      </Alert>
      <div>
        <Button variant="default" onClick={resetErrorBoundary} data-element="render_error_retry">
          再試行
        </Button>
      </div>
    </Stack>
  </Container>
);
