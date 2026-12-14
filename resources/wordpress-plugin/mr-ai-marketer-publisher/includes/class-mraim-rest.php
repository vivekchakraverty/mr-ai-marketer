<?php
/**
 * The routes the app calls.
 *
 * Everything the app sends carries a reference of its own, stored on what is made. Sending the
 * same reference again returns the existing post or image, so a lost reply never turns into a
 * duplicate.
 *
 * @package Mr_AI_Marketer_Publisher
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Mraim_Rest {

	const ROUTE_NAMESPACE = 'mr-ai-marketer/v1';
	const POST_REF        = '_mraim_ref';
	const MEDIA_REF       = '_mraim_media_ref';

	const IMAGE_TYPES = array(
		'image/jpeg' => 'jpg',
		'image/png'  => 'png',
		'image/gif'  => 'gif',
		'image/webp' => 'webp',
	);

	public static function register_routes() {
		$routes = array(
			'/verify'       => 'verify',
			'/media'        => 'create_media',
			'/posts'        => 'create_post',
			'/posts/status' => 'post_status',
			'/posts/cancel' => 'cancel_post',
		);
		foreach ( $routes as $route => $method ) {
			register_rest_route(
				self::ROUTE_NAMESPACE,
				$route,
				array(
					'methods'             => 'POST',
					'callback'            => array( __CLASS__, $method ),
					'permission_callback' => array( 'Mraim_Auth', 'check' ),
				)
			);
		}
	}

	public static function verify( $request ) {
		$challenge = (string) $request->get_param( 'challenge' );
		if ( ! preg_match( '/^[a-f0-9]{32}$/', $challenge ) ) {
			return self::bad_request( __( 'The verification request is not valid.', 'mr-ai-marketer-publisher' ) );
		}
		$home = home_url();
		return rest_ensure_response(
			array(
				'home_url'       => $home,
				'site_name'      => wp_specialchars_decode( get_bloginfo( 'name' ), ENT_QUOTES ),
				'author'         => wp_get_current_user()->display_name,
				'plugin_version' => MRAIM_VERSION,
				'proof'          => Mraim_Auth::prove( "verify\n" . $challenge . "\n" . $home ),
			)
		);
	}

	public static function create_media( $request ) {
		$ref = self::ref( $request );
		if ( ! $ref ) {
			return self::bad_request( __( 'The image has no reference.', 'mr-ai-marketer-publisher' ) );
		}
		$existing = self::find( 'attachment', self::MEDIA_REF, $ref );
		if ( $existing ) {
			return self::media_response( $existing->ID );
		}

		// phpcs:ignore WordPress.PHP.DiscouragedPHPFunctions.obfuscation_base64_decode -- image bytes inside JSON.
		$bytes = base64_decode( (string) $request->get_param( 'data' ), true );
		$info  = $bytes ? @getimagesizefromstring( $bytes ) : false; // phpcs:ignore WordPress.PHP.NoSilencedErrors
		// The type comes from the bytes and the extension from the type. The name that was sent
		// decides neither, so nothing executable can be stored under this route.
		if ( ! $info || ! isset( self::IMAGE_TYPES[ $info['mime'] ] ) ) {
			return self::bad_request( __( 'That file is not a JPEG, PNG, GIF or WebP image.', 'mr-ai-marketer-publisher' ) );
		}
		$stem = sanitize_file_name( pathinfo( (string) $request->get_param( 'filename' ), PATHINFO_FILENAME ) );
		$stem = str_replace( '.', '-', $stem );
		$name = ( $stem ? $stem : 'image' ) . '.' . self::IMAGE_TYPES[ $info['mime'] ];

		$upload = wp_upload_bits( $name, null, $bytes );
		if ( ! empty( $upload['error'] ) ) {
			return new WP_Error( 'mraim_upload_failed', $upload['error'], array( 'status' => 500 ) );
		}

		require_once ABSPATH . 'wp-admin/includes/image.php';
		$alt = sanitize_text_field( (string) $request->get_param( 'alt' ) );
		$id  = wp_insert_attachment(
			wp_slash(
				array(
					'post_mime_type' => $info['mime'],
					'post_title'     => $alt ? $alt : $stem,
					'post_status'    => 'inherit',
					'meta_input'     => array(
						self::MEDIA_REF            => $ref,
						'_wp_attachment_image_alt' => $alt,
					),
				)
			),
			$upload['file'],
			0,
			true
		);
		if ( is_wp_error( $id ) ) {
			wp_delete_file( $upload['file'] );
			return self::failed( $id );
		}
		wp_update_attachment_metadata( $id, wp_generate_attachment_metadata( $id, $upload['file'] ) );
		return self::media_response( $id );
	}

	public static function create_post( $request ) {
		$ref = self::ref( $request );
		if ( ! $ref ) {
			return self::bad_request( __( 'The post has no reference.', 'mr-ai-marketer-publisher' ) );
		}
		$existing = self::find( 'post', self::POST_REF, $ref );
		if ( $existing ) {
			return self::post_response( $existing );
		}

		$title   = sanitize_text_field( (string) $request->get_param( 'title' ) );
		$content = wp_kses_post( (string) $request->get_param( 'content' ) );
		if ( '' === $title || '' === trim( $content ) ) {
			return self::bad_request( __( 'A post needs a title and some text.', 'mr-ai-marketer-publisher' ) );
		}

		$fields = array(
			'post_type'     => 'post',
			'post_title'    => $title,
			'post_name'     => sanitize_title( (string) $request->get_param( 'slug' ) ),
			'post_content'  => $content,
			'post_excerpt'  => sanitize_textarea_field( (string) $request->get_param( 'excerpt' ) ),
			'post_author'   => get_current_user_id(),
			'post_status'   => 'publish',
			'post_category' => self::category_ids( (array) $request->get_param( 'categories' ) ),
			'tags_input'    => array_map( 'sanitize_text_field', array_filter( (array) $request->get_param( 'tags' ), 'is_string' ) ),
			'meta_input'    => array( self::POST_REF => $ref ),
		);

		$when = (string) $request->get_param( 'publish_at' );
		if ( '' !== $when ) {
			$timestamp = strtotime( $when );
			if ( ! $timestamp ) {
				return self::bad_request( __( 'The publishing time is not valid.', 'mr-ai-marketer-publisher' ) );
			}
			if ( $timestamp > time() ) {
				$gmt                     = gmdate( 'Y-m-d H:i:s', $timestamp );
				$fields['post_status']   = 'future';
				$fields['post_date_gmt'] = $gmt;
				$fields['post_date']     = get_date_from_gmt( $gmt );
			}
		}

		$id = wp_insert_post( wp_slash( $fields ), true );
		if ( is_wp_error( $id ) ) {
			return self::failed( $id );
		}

		$cover = absint( $request->get_param( 'featured_media' ) );
		if ( $cover && wp_attachment_is_image( $cover ) ) {
			set_post_thumbnail( $id, $cover );
		}
		return self::post_response( get_post( $id ) );
	}

	public static function post_status( $request ) {
		$post = self::find( 'post', self::POST_REF, self::ref( $request ) );
		if ( ! $post ) {
			return rest_ensure_response( array( 'status' => 'missing' ) );
		}
		// WordPress only runs its schedule when somebody visits. If it is behind, catch up now.
		if ( 'future' === $post->post_status && strtotime( $post->post_date_gmt . ' UTC' ) <= time() ) {
			wp_publish_post( $post->ID );
			$post = get_post( $post->ID );
		}
		return self::post_response( $post );
	}

	public static function cancel_post( $request ) {
		$post = self::find( 'post', self::POST_REF, self::ref( $request ) );
		if ( ! $post ) {
			return rest_ensure_response( array( 'status' => 'missing' ) );
		}
		// Only a post still waiting. A published one is the site's, and its status says so.
		if ( 'future' === $post->post_status ) {
			if ( ! wp_trash_post( $post->ID ) ) {
				return new WP_Error( 'mraim_cancel_failed', __( 'WordPress could not move the scheduled post to the trash.', 'mr-ai-marketer-publisher' ), array( 'status' => 500 ) );
			}
			$post = get_post( $post->ID );
			if ( ! $post ) {
				// Sites that set EMPTY_TRASH_DAYS to 0 delete straight away.
				return rest_ensure_response( array( 'status' => 'missing' ) );
			}
		}
		return self::post_response( $post );
	}

	private static function ref( $request ) {
		$ref = (string) $request->get_param( 'ref' );
		return preg_match( '/^[A-Za-z0-9:-]{8,100}$/', $ref ) ? $ref : '';
	}

	private static function find( $type, $meta_key, $ref ) {
		if ( ! $ref ) {
			return null;
		}
		$found = get_posts(
			array(
				'post_type'        => $type,
				// Named one by one: 'any' leaves out the trash, and a trashed post must not be made again.
				'post_status'      => array( 'publish', 'future', 'draft', 'pending', 'private', 'trash', 'inherit' ),
				'meta_key'         => $meta_key, // phpcs:ignore WordPress.DB.SlowDBQuery
				'meta_value'       => $ref, // phpcs:ignore WordPress.DB.SlowDBQuery
				'numberposts'      => 1,
				'suppress_filters' => true,
			)
		);
		return $found ? $found[0] : null;
	}

	private static function category_ids( $names ) {
		$ids = array();
		foreach ( $names as $name ) {
			$name = is_string( $name ) ? sanitize_text_field( $name ) : '';
			if ( '' === $name ) {
				continue;
			}
			$term = term_exists( $name, 'category' );
			if ( ! $term && current_user_can( 'manage_categories' ) ) {
				$term = wp_insert_term( $name, 'category' );
			}
			if ( is_array( $term ) ) {
				$ids[] = (int) $term['term_id'];
			}
		}
		return $ids;
	}

	private static function post_response( $post ) {
		return rest_ensure_response(
			array(
				'id'     => $post->ID,
				'status' => $post->post_status,
				// A scheduled post has only a preview address until it is out.
				'url'    => 'publish' === $post->post_status ? get_permalink( $post ) : '',
				'date'   => gmdate( 'c', strtotime( $post->post_date_gmt . ' UTC' ) ),
			)
		);
	}

	private static function media_response( $id ) {
		return rest_ensure_response(
			array(
				'id'  => $id,
				'url' => wp_get_attachment_url( $id ),
			)
		);
	}

	private static function bad_request( $message ) {
		return new WP_Error( 'mraim_invalid', $message, array( 'status' => 400 ) );
	}

	private static function failed( $error ) {
		return new WP_Error( 'mraim_failed', $error->get_error_message(), array( 'status' => 500 ) );
	}
}
