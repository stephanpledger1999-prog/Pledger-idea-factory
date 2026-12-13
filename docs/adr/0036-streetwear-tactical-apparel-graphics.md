# ADR 0036: Streetwear and tactical apparel graphics: layout and lettering styles, the image-and-words lockup, a starter direction and design variants

- Status: Accepted (Stephan's streetwear / tactical graphic design requirement, 2026-12-13 01:01 UTC). Built and tested in the cloud container with simulated CLIs; real images on the PC decide whether the look is right
- Date: 2026-12-13
- Extends: ADR 0034 (style library and blending), ADR 0033 (art direction, starters, reference study), ADR 0031 (saved directions), ADR 0025 (Studio passes), ADR 0019 (colorways), ADR 0018 (product files and mockups). ADR 0035 is Artwork DNA (built in parallel)

## Context
Stephan wants original apparel graphics with the overall feel and quality of premium faith, warrior and strength streetwear brands (large monochrome back prints, distressed ink, emblem and ring-text layouts, engraved / woodcut / tattoo-flash linework, bold uppercase, stencil and blackletter lettering, faith, discipline and warfare themes), never copied artwork, slogans, logos or identities. He asked for three separate modes (standalone graphic, product application, mockup), variations within the same visual language (composition, typography, typography-led, illustration-led, black / white ink, distressed / clean, transparent master), one master reused across shirts, hoodies and hats, and reference images read for composition, text placement, illustration style, texture, colour, symbolism, tone, print feel, readability and commercial feel.

The inspection found most of the machinery already in place:
- Standalone graphics: the `apparel_graphic` and `typography_graphic` templates (ADR 0030) already render "a finished garment graphic, centred on a plain flat background, no mockup, no shirt"; a mockup is never needed to make the design.
- Product application: `adapt` makes product files from the untouched master (tee front/back/left chest/sleeve, hoodie front/back, hat front/side/rear, sticker and more) with transparent backgrounds where the product needs one.
- Mockups: `adapt --mockup` and the Studio's product mockup make pictures of the product separately; the showcase places saved art on a tee unchanged.
- Ink versions: colorways (ADR 0019) make black-ink, white-ink, black-and-white and two-ink versions locally, transparent outside the art; Artwork Color (ADR 0029) previews them on the garment.
- Reference images: the direction's reference study (ADR 0033) reads picked traits into reusable guidance; style extraction (ADR 0034) maps an image onto the library.

What was missing: the design language itself (layouts and lettering as styles a blend can own, so a piece is designed as one lockup rather than a picture with a caption), a ready-made direction for this genre, design variants of one master, a colour-keeping transparent master, the apparel traits in reference reading, and knowledge entries for the genre.

## Decision

### 1. Two new style categories in the library (`generation/creative/visual_styles.py`)
- **Apparel layout** (owns composition, affinity 6 so a chosen layout at influence 40 or more beats an artistic style's composition): circular emblem with ring text, badge and crest, poster layout, back-print statement, balanced negative space.
- **Typography** (owns lettering, affinity 4): bold uppercase, distressed lettering, military stencil, blackletter, curved and arched text, stacked type.
- New entries in existing categories: tattoo flash (tattoo), pen and ink (medium), religious iconography, tactical and militant symbolism, strength culture (artistic styles). The rest of the requested list already existed (blackwork, etching, engraving, crosshatching, woodcut, gothic, dark fantasy, cracked, distressed, halftone, grain, rough brush, screen print).
- Twenty curated pairings; recommend signals for tactical, military, warrior, warfare, spiritual, discipline, strength, powerlifting, brotherhood, emblem, badge, back print and flash. Recommend may add one layout and one lettering style on top of its six looks. Custom styles described as lettering or a layout land in those categories.

### 2. The lockup rule
When a blend holds a layout or a lettering style, every stage is told to design the illustration and the words as one locked-up garment graphic (words on the layout's structure, the same line weight and texture, the slogan's meaning fitting the image, printable shapes): the reasoning stages get `LOCKUP_RULE`, the image instruction ends with "Image and lettering locked up as one printable garment graphic." and puts composition, lettering, colour and surface first so the 520-character cap never drops them, and the critique asks whether it is a finished graphic or a drawing with text placed near it. Blends without layout or lettering are unchanged.

### 3. Starter direction "Tactical Faith Streetwear" (`api/directions.py`)
Offered beside Anime Gym Streetwear in Create and appliable to an older direction (`apply-starter` with `tactical_faith_streetwear`): symbolic, mature, bold, intricate, subtle gym imagery; lettering drawn into the art; front emblem and back print on oversized tees, hoodies and hats; one ink (ink black, bone white); styles engraving (lead), woodcut, tattoo flash, religious iconography, tactical symbolism, circular emblem, bold uppercase, arched text, distressed, pure black and white; themes faith, purpose, sacrifice, strength, discipline, spiritual warfare, resilience, courage, accountability, brotherhood, ambition. It avoids copied brand artwork, slogans or logos, real unit insignia, hate or extremist imagery, gore, cartoon characters, clip-art crosses and flags, full colour, hairlines and text placed beside the picture. No brand is named in it.

### 4. Design variants of one master (Studio, `knowledge/studio.py`)
A variation or refine pass can carry one variant: alternate composition, alternate typography, typography-led, illustration-led, distressed or clean. The instruction says what changes and what is kept "so it stays in the same visual language as image 1". Variants need a starting version; each result is a new version and the original stays. The Studio shows them as chips under "Design variant".

### 5. Transparent print master (colorways)
A new colour version `transparent`: the master's own colours with the background removed, stored as its own child artwork like the other versions, ready for `adapt` and the showcase.

### 6. Reference images
Five more traits to pick per reference image: text placement, symbolism, print feel, readability, commercial feel. The study prompt (`reference-study-v2`) asks how the words sit against the image, what the symbols stand for, how the print feels, what keeps it readable at a distance and what makes it feel like a premium garment graphic, still never naming or describing characters, logos, lettering text, brands or artists.

### 7. Knowledge (seed version 3)
Five entries: emblem lockup, monochrome back print, military stencil lettering, faith / warrior / strength streetwear, and the pitfall "a picture with text added".

## How the acceptance criteria are met
1. Original standalone graphics in this aesthetic: the starter direction (or the styles in any direction) through the normal Create flow.
2. Without a shirt: the apparel and typography templates render on a plain background, never a mockup.
3. Mockups separately: `adapt --mockup` / Make product files with mockups, or the Studio product mockup; the showcase for tees.
4. Variations in the same visual language: Studio variations with a design variant.
5. Typography-led and illustration-led: the two variants.
6. One master across products: Make product files (tee, hoodie, hat, sticker...) from the untouched master or from its ink versions.
7. Transparent backgrounds: the transparent, black ink and white ink colour versions and every product file on a transparent product.
8. Looks like real apparel graphics: judged on real images on the PC.

## Data
No migration. Styles are seed data; the starter is code; variants live in a pass's stored controls; the new colour version and reference traits use existing columns.

## Limits
- Whether the results look like premium apparel graphics is decided only on real images (PC batch).
- Image models still misspell lettering sometimes; the text rule asks for the exact words and the critique flags errors, but a person checks before printing.
- Ring text drawn by the image model may not sit on a perfect arc; the Studio's text layers can set exact curved type when it matters.
- Ink versions are separated by brightness (ADR 0019); art drawn with light lines needs "white ink" vs "black ink" chosen by a person.
