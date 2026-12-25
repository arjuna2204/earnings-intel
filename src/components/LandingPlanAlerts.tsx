"use client";

import { PlanAlerts } from "@/components/BuyPlans";
import { useOwner, usePlans } from "@/components/plans-client";

/** Home page: buy-plan alerts for the owner (nothing for anyone else). */
export default function LandingPlanAlerts() {
  const owner = useOwner();
  const { data } = usePlans(owner === true);
  if (owner !== true || !data?.alerts.length) return null;
  return (
    <div className="mt-10">
      <PlanAlerts alerts={data.alerts} plans={data.plans} compact />
    </div>
  );
}
