"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { formatApiError } from "@/lib/api/errors";
import { financeApi, type GatewayCheckResult } from "@/lib/api/finance";

/**
 * "Check with Paystack" for an online payment stuck on pending (or marked
 * failed when the parent says it went through). The API credits the
 * invoice if Paystack confirms payment, and logs every check.
 */
export function CheckGatewayButton({
  paymentId,
  onResult,
  mine = false,
  label = "Check with Paystack",
  variant = "ghost",
}: {
  paymentId: string;
  /** The row may change status (and drop this button), so the parent shows the message. */
  onResult: (result: GatewayCheckResult) => void;
  /** Parent app: check through the parent route (own payments only). */
  mine?: boolean;
  label?: string;
  variant?: "primary" | "secondary" | "ghost";
}) {
  const queryClient = useQueryClient();
  const check = useMutation({
    mutationFn: () =>
      mine ? financeApi.checkMyPayment(paymentId) : financeApi.checkGateway(paymentId),
    onSuccess: (data) => {
      onResult(data);
      void queryClient.invalidateQueries({ queryKey: ["finance"] });
      void queryClient.invalidateQueries({ queryKey: ["academics", "student-profile"] });
    },
  });

  return (
    <span className="inline-flex max-w-[18rem] flex-col items-end whitespace-normal text-right">
      <Button
        variant={variant}
        size="sm"
        onClick={() => check.mutate()}
        disabled={check.isPending}
      >
        {check.isPending ? "Checking…" : label}
      </Button>
      {check.isError ? (
        <span role="alert" className="mt-1 text-xs text-danger-ink">
          {formatApiError(check.error, "Could not check with Paystack")}
        </span>
      ) : null}
    </span>
  );
}
