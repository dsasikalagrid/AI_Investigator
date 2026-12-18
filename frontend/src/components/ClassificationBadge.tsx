import type { FlakinessClassification } from "../types";

const BADGE_META: Record<
  FlakinessClassification,
  { label: string; className: string }
> = {
  suspected_flaky: {
    label: "Suspected flaky",
    className: "badge badge-flaky",
  },
  insufficient_data: {
    label: "Insufficient data",
    className: "badge badge-muted",
  },
  consistent_pass: {
    label: "Consistent pass",
    className: "badge badge-pass",
  },
  consistent_fail: {
    label: "Consistent fail",
    className: "badge badge-fail",
  },
};

export function ClassificationBadge({
  classification,
}: {
  classification: FlakinessClassification;
}) {
  const { label, className } = BADGE_META[classification];
  return <span className={className}>{label}</span>;
}

