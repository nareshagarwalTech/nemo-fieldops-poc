/** The AWS copy is the only one that is not opened on this computer. */
export const onAws = (): boolean => typeof location !== "undefined" && !/^(localhost|127\.|\[::1\])/.test(location.hostname);
