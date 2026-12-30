<template>
	<!-- The Vecto AI mark in its circle (canvas board 120). `animate`: it pops in and its small star orbits once
	(the Thinking motion), then rests; off with reduced motion. -->
	<span
		class="inline-flex shrink-0 items-center justify-center rounded-full border border-vecto-line bg-vecto-surface"
		:class="animate && 'ai-mark-pop'"
		:style="{ width: `${size}px`, height: `${size}px` }"
		aria-hidden="true"
	>
		<svg :width="size * 0.45" :height="size * 0.45" viewBox="0 0 24 24">
			<path class="fill-vecto-signal" d="M11 3l1.9 5.1L18 10l-5.1 1.9L11 17l-1.9-5.1L4 10l5.1-1.9z" />
			<g :class="animate && 'ai-mark-orbit'">
				<path
					class="fill-vecto-signal"
					d="M18.5 14l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z"
				/>
			</g>
		</svg>
	</span>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ size?: number; animate?: boolean }>(), { size: 84, animate: false })
</script>

<style scoped>
.ai-mark-pop {
	animation: ai-mark-pop 420ms cubic-bezier(0.34, 1.56, 0.64, 1) both;
}
.ai-mark-orbit {
	transform-origin: 11px 10px;
	animation: ai-mark-orbit 1200ms ease-in-out 300ms both;
}
@keyframes ai-mark-pop {
	from {
		opacity: 0;
		transform: scale(0.6);
	}
	to {
		opacity: 1;
		transform: scale(1);
	}
}
@keyframes ai-mark-orbit {
	from {
		transform: rotate(0deg);
	}
	to {
		transform: rotate(360deg);
	}
}
@media (prefers-reduced-motion: reduce) {
	.ai-mark-pop,
	.ai-mark-orbit {
		animation: none;
	}
}
</style>
