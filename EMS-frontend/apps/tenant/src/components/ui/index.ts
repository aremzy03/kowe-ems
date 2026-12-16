export {
  Button,
  buttonClass,
  type ButtonProps,
  type ButtonVariant,
  type ButtonSize,
} from "./button";
export {
  Card,
  CardHeader,
  CardTitle,
  CardBody,
  type CardProps,
  type CardAccentTop,
} from "./card";
export { Input, type InputProps } from "./input";
export { Label, type LabelProps } from "./label";
export { Textarea, type TextareaProps } from "./textarea";
export { Select, type SelectProps } from "./select";
export { Badge, type BadgeProps, type BadgeVariant } from "./badge";
export { Table, THead, TBody, TR, TH, TD } from "./table";
export { EmptyState, type EmptyStateProps } from "./empty-state";
export { PageHeader, type PageHeaderProps } from "./page-header";
export { KpiCard, type KpiCardProps, type KpiTone } from "./kpi-card";
export { PencilAside, type PencilAsideProps } from "./pencil-aside";
export {
  PencilBars,
  weekdayAttendanceRates,
  type PencilBar,
  type PencilBarsProps,
} from "./pencil-bars";
export { Money, type MoneyProps } from "./money";
export { SectionError, SectionLoading } from "./section-state";
export { Pager, pagerSummary, type PagerProps } from "./pager";
export {
  DeleteButton,
  EditButton,
  IconButton,
  type IconButtonProps,
  type RowActionProps,
} from "./icon-button";

// Client-only primitives (Modal, Toast) live in `@/components/ui/client`
// so server pages can import this barrel without pulling client chunks.
export { ThemeSwitch } from "./theme-switch";
