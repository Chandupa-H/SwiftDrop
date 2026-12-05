import { redirect } from "next/navigation";

export const metadata = {
  title: "Merchant Sign In — SwiftDrop",
  description: "Sign in to your SwiftDrop merchant portal.",
};

export default function MerchantLoginPage() {
  redirect("/login?redirect=/merchant/dashboard");
}

