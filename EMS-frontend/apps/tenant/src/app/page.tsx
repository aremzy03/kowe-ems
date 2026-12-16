import { redirect } from "next/navigation";

/** A school's address opens its sign-in page; there is no portal home. */
export default function HomePage() {
  redirect("/login");
}
