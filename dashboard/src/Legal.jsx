import { ArrowLeft } from 'lucide-react';

export default function Legal() {
    return (
        <div className="min-h-screen bg-paper text-ink2">
            <header className="border-b border-rule sticky top-0 bg-paper z-10">
                <div className="max-w-[65ch] mx-auto px-6 py-3 flex items-center">
                    <button onClick={() => { window.location.hash = '#app'; }} className="btn-quiet">
                        <ArrowLeft size={16} /> Back
                    </button>
                </div>
            </header>
            <main className="max-w-[65ch] mx-auto px-6 py-12">
                <h1 className="font-display lowercase text-3xl md:text-4xl text-ink mb-3">Legal information</h1>
                <p className="text-sm text-muted">Product-specific terms and privacy information have not yet been provided for this prototype.</p>
            </main>
        </div>
    );
}
