import Link from "next/link";

export default function NotFound() {
  return (
    <div className="py-20 text-center">
      <h1 className="gold-text text-2xl font-semibold">Page not found</h1>
      <Link href="/" className="mt-4 inline-block text-sm text-gold hover:underline">
        Back to the Command Center
      </Link>
    </div>
  );
}
