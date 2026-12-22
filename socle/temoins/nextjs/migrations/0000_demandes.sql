CREATE TABLE `budgets` (
	`id` text PRIMARY KEY NOT NULL,
	`creeLe` integer NOT NULL,
	`modifieLe` integer NOT NULL,
	`creePar` text NOT NULL,
	`libelle` text NOT NULL,
	`plafondCentimes` integer NOT NULL
);
--> statement-breakpoint
CREATE TABLE `demandes` (
	`id` text PRIMARY KEY NOT NULL,
	`creeLe` integer NOT NULL,
	`modifieLe` integer NOT NULL,
	`proprietaire` text NOT NULL,
	`titre` text NOT NULL,
	`statut` text DEFAULT 'attente' NOT NULL,
	`budget` text,
	FOREIGN KEY (`budget`) REFERENCES `budgets`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE INDEX `demandes_proprietaire` ON `demandes` (`proprietaire`,`creeLe`);--> statement-breakpoint
CREATE INDEX `demandes_budget` ON `demandes` (`budget`);--> statement-breakpoint
CREATE TABLE `lignes` (
	`id` text PRIMARY KEY NOT NULL,
	`creeLe` integer NOT NULL,
	`modifieLe` integer NOT NULL,
	`proprietaire` text NOT NULL,
	`demande` text NOT NULL,
	`libelle` text NOT NULL,
	`montantCentimes` integer NOT NULL,
	FOREIGN KEY (`demande`) REFERENCES `demandes`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE INDEX `lignes_proprietaire` ON `lignes` (`proprietaire`,`creeLe`);--> statement-breakpoint
CREATE INDEX `lignes_demande` ON `lignes` (`demande`);