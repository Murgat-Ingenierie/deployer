CREATE TABLE `demandes` (
	`id` text PRIMARY KEY NOT NULL,
	`creeLe` integer NOT NULL,
	`modifieLe` integer NOT NULL,
	`proprietaire` text NOT NULL,
	`titre` text NOT NULL,
	`montantCentimes` integer NOT NULL,
	`close` integer DEFAULT false NOT NULL
);
--> statement-breakpoint
CREATE INDEX `demandes_proprietaire` ON `demandes` (`proprietaire`,`creeLe`);