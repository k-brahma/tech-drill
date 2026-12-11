<script>
  import { goto } from '$app/navigation'
  import { isAuthenticated } from '$lib/auth.js'
  import { onMount } from 'svelte'

  // LP は持たない。認証状態に応じて即リダイレクトする
  onMount(() => {
    if ($isAuthenticated) {
      goto('/drill', { replaceState: true })
    } else {
      goto('/login', { replaceState: true })
    }
  })
</script>

<svelte:head>
  <title>TechDrill</title>
</svelte:head>

<div class="redirecting">
  <div class="spinner"></div>
</div>

<style>
  .redirecting {
    min-height: 60vh;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .spinner {
    width: 2.5rem;
    height: 2.5rem;
    border: 2px solid #e5e7eb;
    border-bottom-color: #4f46e5;
    border-radius: 50%;
    animation: spin 1s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
