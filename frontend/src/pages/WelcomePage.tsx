import { useState } from 'react'

import { type Example, EXAMPLES } from '../features/welcome/examples'
import { Hero, WelcomeHeader } from '../features/welcome/Hero'
import { Ending, HowItWorks, Separation, Workflows } from '../features/welcome/Sections'

/** What the app does, for people who are not signed in. Everything on this page must be true. */
export function WelcomePage() {
  const [example, setExample] = useState<Example>(EXAMPLES[2]!)
  return (
    <div data-color={example.color} className="relative bg-white text-ink">
      <WelcomeHeader />
      <main>
        <Hero example={example} onChoose={setExample} />
        {/* It covers the last pixel above. Otherwise some zoom levels show a line below the example. */}
        <div className="relative -mt-px bg-white">
          <HowItWorks />
          <Workflows />
          <Separation />
          <Ending />
        </div>
      </main>
    </div>
  )
}
